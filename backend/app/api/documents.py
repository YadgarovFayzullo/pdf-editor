import asyncio
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.datastructures import UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import current_user, get_app_settings
from app.config import Settings
from app.db import get_db
from app.models import Document, Operation, Organization, User
from app.pdf.tasks import task_apply, task_export, task_inspect, task_layout, task_render
from app.pdf.types import EditError, PdfError, SpanEdit, SpanInfo
from app.storage import Storage, get_storage
from app.workdir import ensure_local
from app.workers import PdfWorkers

router = APIRouter(prefix="/documents", tags=["documents"])

CHUNK = 1024 * 1024
MULTIPART_OVERHEAD = 64 * 1024  # границы/заголовки/поле password поверх самого файла
MAX_FILENAME = 200
OPENED_WRITE_INTERVAL = timedelta(minutes=5)


def get_pdf_workers(request: Request) -> PdfWorkers:
    return request.app.state.workers


def safe_filename(name: str | None) -> str:
    base = os.path.basename((name or "").replace("\\", "/")).strip()
    base = "".join(ch for ch in base if ch.isprintable())
    return (base or "document.pdf")[:MAX_FILENAME]


def get_owned_document(doc_id: str, user: User, db: Session) -> Document:
    doc = db.get(Document, doc_id)
    if doc is None or doc.owner_id != user.id:
        raise HTTPException(404, "document not found")
    now = datetime.now(timezone.utc)
    last = doc.last_opened_at
    if last.tzinfo is None:  # SQLite отдаёт naive-время (в UTC)
        last = last.replace(tzinfo=timezone.utc)
    # пишем не чаще раза в 5 минут: метка читается на каждый запрос, а нужна грубо
    if now - last > OPENED_WRITE_INTERVAL:
        doc.last_opened_at = now
        db.commit()
    return doc


def active_ops(db: Session, doc: Document) -> list[tuple[int, dict]]:
    rows = db.execute(
        select(Operation.seq, Operation.payload)
        .where(Operation.document_id == doc.id, Operation.undone.is_(False))
        .order_by(Operation.seq)
    ).all()
    return [(seq, payload) for seq, payload in rows]


def local_original(doc: "Document | DocSnap", storage: Storage, settings: Settings) -> Path:
    """Синхронная. Оригинала нет (документ удалили параллельным запросом) — 404."""
    try:
        return ensure_local(
            doc.id, doc.original_key, storage, settings.work_dir, settings.work_dir_max_mb * 1024 * 1024
        )
    except FileNotFoundError:
        raise HTTPException(404, "document not found")


async def run_on_doc(doc: "DocSnap", storage: Storage, settings: Settings, workers: PdfWorkers, fn, *args):
    """fn(doc_id, path, ops, *args) в воркере документа. Локальную копию могли
    вытеснить или удалить между выдачей пути и чтением в воркере — тогда она
    скачивается заново и задача повторяется один раз."""
    for attempt in range(2):
        path = await asyncio.to_thread(local_original, doc, storage, settings)
        try:
            return await workers.run(doc.id, fn, doc.id, str(path), doc.ops, *args)
        except FileNotFoundError:
            if attempt:
                raise HTTPException(404, "document not found")


@dataclass(frozen=True)
class DocSnap:
    """Снимок документа и активных операций: читается в потоке, а на event loop
    отдаётся уже без обращений к сессии (атрибуты ORM-объекта могли бы лениво
    подгрузиться прямо на loop)."""

    id: str
    filename: str
    page_count: int
    original_key: str
    revision: int
    ops: list[tuple[int, dict]]


def load_snapshot(doc_id: str, user: User, db: Session) -> DocSnap:
    """Синхронная: вызывать через asyncio.to_thread (или из sync-хендлера)."""
    doc = get_owned_document(doc_id, user, db)
    # revision читаем явным запросом: сессия бывает без expire_on_commit
    revision = db.execute(
        select(Document.revision).where(Document.id == doc.id).execution_options(populate_existing=True)
    ).scalar_one()
    return DocSnap(
        id=doc.id,
        filename=doc.filename,
        page_count=doc.page_count,
        original_key=doc.original_key,
        revision=revision,
        ops=active_ops(db, doc),
    )


def _check_page(doc, n: int) -> None:
    if not 0 <= n < doc.page_count:
        raise HTTPException(404, "page not found")


async def _read_limited(file: UploadFile, limit: int) -> bytes:
    buf = bytearray()
    while chunk := await file.read(CHUNK):
        buf += chunk
        if len(buf) > limit:
            raise HTTPException(413, {"code": "too_large"})
    return bytes(buf)


UPLOAD_OPENAPI = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "password": {"type": "string"},
                    },
                }
            }
        },
    }
}


def _cap_request_body(request: Request, limit: int) -> None:
    """Считает байты тела по мере поступления и обрывает 413 на превышении:
    без этого request.form() спулит всё тело на диск (а при chunked нет и Content-Length)."""
    original = request._receive
    total = 0

    async def counting():
        nonlocal total
        message = await original()
        if message["type"] == "http.request":
            total += len(message.get("body", b""))
            if total > limit:
                raise HTTPException(413, {"code": "too_large"})
        return message

    request._receive = counting


def _save_new_document(db: Session, doc: Document) -> None:
    db.add(doc)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise


@router.post("", status_code=201, openapi_extra=UPLOAD_OPENAPI)
async def upload(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    storage: Storage = Depends(get_storage),
    workers: PdfWorkers = Depends(get_pdf_workers),
) -> dict:
    org = await asyncio.to_thread(db.get, Organization, user.org_id)
    limit = org.max_file_mb * 1024 * 1024
    # Фреймворк складывает всё multipart-тело во временный файл ещё до нашего кода и
    # не ограничивает его размер, поэтому огромную загрузку отсекаем по Content-Length
    # до разбора формы (потоковый предел ниже — для запросов без/с неверным заголовком).
    try:
        declared = int(request.headers.get("content-length", "0"))
    except ValueError:
        declared = 0
    if declared > limit + MULTIPART_OVERHEAD:
        raise HTTPException(413, {"code": "too_large"})
    _cap_request_body(request, limit + MULTIPART_OVERHEAD)
    form = await request.form()
    file = form.get("file")
    if not isinstance(file, UploadFile):
        raise HTTPException(422, "file is required")
    password = form.get("password")
    password = password if isinstance(password, str) else None
    data = await _read_limited(file, limit)
    try:
        info = await workers.run(None, task_inspect, data, password or None, org.max_pages)
    except PdfError as e:
        raise HTTPException(422, {"code": e.code})
    doc_id = str(uuid.uuid4())
    key = f"docs/{doc_id}/original.pdf"
    await asyncio.to_thread(storage.put, key, info.clean_bytes)
    filename = safe_filename(file.filename)
    doc = Document(
        id=doc_id,
        owner_id=user.id,
        filename=filename,
        page_count=info.page_count,
        page_kinds=list(info.page_kinds),
        original_key=key,
    )
    try:
        await asyncio.to_thread(_save_new_document, db, doc)
    except Exception:
        await asyncio.to_thread(storage.delete, key)
        raise
    return {
        "id": doc_id,
        "filename": filename,
        "page_count": info.page_count,
        "page_kinds": list(info.page_kinds),
        "revision": 0,
    }


@router.get("")
def list_documents(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(
        select(Document).where(Document.owner_id == user.id).order_by(Document.created_at.desc())
    ).all()
    return [
        {
            "id": d.id,
            "filename": d.filename,
            "page_count": d.page_count,
            "created_at": d.created_at,
            "last_opened_at": d.last_opened_at,
        }
        for d in rows
    ]


@router.get("/{doc_id}")
def get_document(
    doc_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    doc = get_owned_document(doc_id, user, db)
    flags = set(
        db.scalars(select(Operation.undone).where(Operation.document_id == doc.id)).all()
    )
    return {
        "id": doc.id,
        "filename": doc.filename,
        "page_count": doc.page_count,
        "page_kinds": doc.page_kinds,
        "revision": doc.revision,
        "can_undo": False in flags,
        "can_redo": True in flags,
    }


@router.delete("/{doc_id}", status_code=204)
def delete_document(
    doc_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    storage: Storage = Depends(get_storage),
    settings: Settings = Depends(get_app_settings),
) -> Response:
    doc = get_owned_document(doc_id, user, db)
    key = doc.original_key
    db.execute(delete(Operation).where(Operation.document_id == doc.id))
    db.delete(doc)
    db.commit()
    storage.delete(key)  # sync-хендлер идёт в threadpool: блокирующий I/O не на event loop
    (Path(settings.work_dir) / f"{doc_id}.pdf").unlink(missing_ok=True)
    return Response(status_code=204)


@router.get("/{doc_id}/pages/{n}/layout")
async def page_layout_json(
    doc_id: str,
    n: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    storage: Storage = Depends(get_storage),
    settings: Settings = Depends(get_app_settings),
    workers: PdfWorkers = Depends(get_pdf_workers),
) -> dict:
    doc = await asyncio.to_thread(load_snapshot, doc_id, user, db)
    _check_page(doc, n)
    return await run_on_doc(doc, storage, settings, workers, task_layout, n)


@router.get("/{doc_id}/pages/{n}/image")
async def page_image(
    doc_id: str,
    n: int,
    scale: float = 1.0,
    v: int | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    storage: Storage = Depends(get_storage),
    settings: Settings = Depends(get_app_settings),
    workers: PdfWorkers = Depends(get_pdf_workers),
) -> Response:
    doc = await asyncio.to_thread(load_snapshot, doc_id, user, db)
    _check_page(doc, n)
    if not 0.1 <= scale <= 4:
        raise HTTPException(422, "scale must be within 0.1..4")
    data = await run_on_doc(doc, storage, settings, workers, task_render, n, scale)
    cache = "private, max-age=86400" if v == doc.revision else "no-store"
    return Response(data, media_type="image/webp", headers={"Cache-Control": cache})


class SpanIn(BaseModel):
    """Спан от клиента (форма как в layout): типы проверяются, больше ему не доверяем."""

    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    id: str = Field(max_length=64)
    bbox: tuple[float, float, float, float]
    origin: tuple[float, float]
    text: str = Field(max_length=10_000)
    font: str = Field(max_length=200)
    size: float = Field(gt=0, le=1000)
    color: int = Field(ge=0, le=0xFFFFFF)
    flags: int = Field(ge=0, le=0xFFFF)
    readable: bool
    horizontal: bool


class EditIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int
    span: SpanIn
    new_text: str = Field(max_length=1000)
    revision: int  # ревизия, по раскладке которой клиент выбрал фрагмент


    @field_validator("new_text")
    @classmethod
    def _no_control_chars(cls, v: str) -> str:
        if any(ord(c) < 0x20 for c in v):
            raise ValueError("control characters are not allowed")
        return v


class HistoryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int


def _check_revision(doc: DocSnap, revision: int) -> None:
    """Клиент видел другую ревизию (устаревшая вкладка): его bbox — от старой раскладки."""
    if doc.revision != revision:
        raise HTTPException(409, {"code": "conflict"})


class ConflictError(Exception):
    """Документ изменился между чтением и записью."""


def _bump_revision(db: Session, doc_id: str, expected: int) -> None:
    """Условное увеличение ревизии: 0 строк — кто-то успел раньше (оптимистичная
    блокировка вместо долгой блокировки строки на время работы воркера)."""
    res = db.execute(
        update(Document)
        .where(Document.id == doc_id, Document.revision == expected)
        .values(revision=Document.revision + 1)
    )
    if res.rowcount != 1:
        raise ConflictError


def _commit_edit(db: Session, doc: DocSnap, payload: dict) -> int:
    try:
        _bump_revision(db, doc.id, doc.revision)
        db.execute(
            delete(Operation).where(Operation.document_id == doc.id, Operation.undone.is_(True))
        )
        seq = max((s for s, _ in doc.ops), default=0) + 1
        db.add(Operation(document_id=doc.id, seq=seq, payload=payload, undone=False))
        db.commit()
    except (ConflictError, IntegrityError):
        db.rollback()
        raise HTTPException(409, {"code": "conflict"})
    except BaseException:
        db.rollback()
        raise
    return doc.revision + 1


@router.post("/{doc_id}/edits")
async def create_edit(
    doc_id: str,
    body: EditIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    storage: Storage = Depends(get_storage),
    settings: Settings = Depends(get_app_settings),
    workers: PdfWorkers = Depends(get_pdf_workers),
) -> dict:
    doc = await asyncio.to_thread(load_snapshot, doc_id, user, db)
    _check_revision(doc, body.revision)
    _check_page(doc, body.page)
    edit = SpanEdit.from_span(body.page, SpanInfo(**body.span.model_dump()), body.new_text)
    try:
        res = await run_on_doc(doc, storage, settings, workers, task_apply, edit.to_dict())
    except EditError as e:
        raise HTTPException(422, {"code": e.code})
    revision = await asyncio.to_thread(_commit_edit, db, doc, edit.to_dict())
    return {"revision": revision, "font_replaced": res["font_replaced"], "scale": res["scale"]}


def _history_state(db: Session, doc_id: str, revision: int) -> dict:
    flags = set(db.scalars(select(Operation.undone).where(Operation.document_id == doc_id)).all())
    return {"revision": revision, "can_undo": False in flags, "can_redo": True in flags}


def _toggle(doc_id: str, revision: int, user: User, db: Session, *, undoing: bool) -> dict:
    doc = load_snapshot(doc_id, user, db)
    if doc.revision != revision:
        db.rollback()
        raise HTTPException(409, {"code": "conflict"})
    q = select(Operation).where(Operation.document_id == doc.id, Operation.undone.is_(not undoing))
    q = q.order_by(Operation.seq.desc() if undoing else Operation.seq).limit(1)
    op = db.scalars(q.execution_options(populate_existing=True)).first()
    if op is None:
        db.rollback()
        raise HTTPException(409, {"code": "nothing_to_undo" if undoing else "nothing_to_redo"})
    try:
        _bump_revision(db, doc.id, doc.revision)
        op.undone = undoing
        db.commit()
    except ConflictError:
        db.rollback()
        raise HTTPException(409, {"code": "conflict"})
    except BaseException:
        db.rollback()
        raise
    return _history_state(db, doc.id, doc.revision + 1)


@router.post("/{doc_id}/undo")
def undo(
    doc_id: str, body: HistoryIn, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    return _toggle(doc_id, body.revision, user, db, undoing=True)


@router.post("/{doc_id}/redo")
def redo(
    doc_id: str, body: HistoryIn, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    return _toggle(doc_id, body.revision, user, db, undoing=False)


def _download_headers(filename: str) -> dict:
    stem = filename[:-4] if filename.lower().endswith(".pdf") else filename
    utf8 = quote(f"{stem}-edited.pdf", safe="")  # percent-encoding: CR/LF/кавычки не пройдут
    return {
        "Content-Disposition": f"attachment; filename=\"edited.pdf\"; filename*=UTF-8''{utf8}",
        "Cache-Control": "no-store",
    }


@router.get("/{doc_id}/download")
async def download(
    doc_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    storage: Storage = Depends(get_storage),
    settings: Settings = Depends(get_app_settings),
    workers: PdfWorkers = Depends(get_pdf_workers),
) -> Response:
    doc = await asyncio.to_thread(load_snapshot, doc_id, user, db)
    data = await run_on_doc(doc, storage, settings, workers, task_export)
    return Response(data, media_type="application/pdf", headers=_download_headers(doc.filename))
