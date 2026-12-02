import asyncio
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.datastructures import UploadFile
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import current_user, get_app_settings
from app.config import Settings
from app.db import get_db
from app.models import Document, Operation, Organization, User
from app.pdf.tasks import task_inspect, task_layout, task_render
from app.pdf.types import PdfError
from app.storage import Storage, get_storage
from app.workers import PdfWorkers

router = APIRouter(prefix="/documents", tags=["documents"])

CHUNK = 1024 * 1024
MULTIPART_OVERHEAD = 64 * 1024  # границы/заголовки/поле password поверх самого файла
MAX_FILENAME = 200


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
    doc.last_opened_at = datetime.now(timezone.utc)
    db.commit()
    return doc


def active_ops(db: Session, doc: Document) -> list[tuple[int, dict]]:
    rows = db.execute(
        select(Operation.seq, Operation.payload)
        .where(Operation.document_id == doc.id, Operation.undone.is_(False))
        .order_by(Operation.seq)
    ).all()
    return [(seq, payload) for seq, payload in rows]


def local_original(doc: Document, storage: Storage, settings: Settings) -> Path:
    path = Path(settings.work_dir) / f"{doc.id}.pdf"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
        tmp.write_bytes(storage.get(doc.original_key))
        os.replace(tmp, path)
    return path


def _check_page(doc: Document, n: int) -> None:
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


@router.post("", status_code=201, openapi_extra=UPLOAD_OPENAPI)
async def upload(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    storage: Storage = Depends(get_storage),
    workers: PdfWorkers = Depends(get_pdf_workers),
) -> dict:
    org = db.get(Organization, user.org_id)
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
    doc = Document(
        id=doc_id,
        owner_id=user.id,
        filename=safe_filename(file.filename),
        page_count=info.page_count,
        page_kinds=list(info.page_kinds),
        original_key=key,
    )
    db.add(doc)
    try:
        db.commit()
    except Exception:
        db.rollback()
        await asyncio.to_thread(storage.delete, key)
        raise
    return {
        "id": doc.id,
        "filename": doc.filename,
        "page_count": doc.page_count,
        "page_kinds": doc.page_kinds,
        "revision": doc.revision,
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
    doc = get_owned_document(doc_id, user, db)
    _check_page(doc, n)
    path = await asyncio.to_thread(local_original, doc, storage, settings)
    ops = [p for _, p in active_ops(db, doc)]
    return await workers.run(doc.id, task_layout, doc.id, str(path), ops, n)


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
    doc = get_owned_document(doc_id, user, db)
    _check_page(doc, n)
    if not 0.1 <= scale <= 4:
        raise HTTPException(422, "scale must be within 0.1..4")
    path = await asyncio.to_thread(local_original, doc, storage, settings)
    ops = [p for _, p in active_ops(db, doc)]
    data = await workers.run(doc.id, task_render, doc.id, str(path), ops, n, scale)
    cache = "private, max-age=86400" if v == doc.revision else "no-store"
    return Response(data, media_type="image/webp", headers={"Cache-Control": cache})
