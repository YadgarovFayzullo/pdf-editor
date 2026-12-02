"""Функции, выполняемые в процессах-воркерах (top-level — для pickle)."""
from dataclasses import asdict
from pathlib import Path

from app.pdf.inspect import inspect_upload, open_pdf
from app.pdf.layout import page_layout
from app.pdf.render import render_page_webp
from app.pdf.replay import WorkingDocs
from app.pdf.types import InspectResult

_docs = WorkingDocs()  # шрифты — из backend/fonts относительно пакета


def task_inspect(data: bytes, password: str | None, max_pages: int) -> InspectResult:
    return inspect_upload(data, password, max_pages)


def task_layout(doc_id: str, path: str, ops: list, page: int) -> dict:
    return asdict(page_layout(_docs.get(doc_id, Path(path), ops), page))


def task_render(doc_id: str, path: str, ops: list, page: int, scale: float) -> bytes:
    return render_page_webp(_docs.get(doc_id, Path(path), ops), page, scale)


def task_apply(doc_id: str, path: str, ops: list, new_op: dict) -> dict:
    return asdict(_docs.apply(doc_id, Path(path), ops, new_op))


def task_export(doc_id: str, path: str, ops: list) -> bytes:
    copy = open_pdf(_docs.get(doc_id, Path(path), ops).tobytes())
    try:
        copy.subset_fonts()
        return copy.tobytes(garbage=3, deflate=True)
    finally:
        copy.close()
