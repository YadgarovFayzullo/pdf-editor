"""Функции, выполняемые в процессах-воркерах (top-level — для pickle).

Модули с pymupdf импортируются лениво внутри функций: веб-процесс импортирует
этот модуль ради ссылок на функции, но PyMuPDF должен жить только в воркерах."""
from dataclasses import asdict
from pathlib import Path

from app.pdf.types import InspectResult

_docs = None


def _working_docs():
    global _docs
    if _docs is None:
        from app.pdf.replay import WorkingDocs

        _docs = WorkingDocs()  # шрифты — из backend/fonts относительно пакета
    return _docs


def task_inspect(data: bytes, password: str | None, max_pages: int) -> InspectResult:
    from app.pdf.inspect import inspect_upload

    return inspect_upload(data, password, max_pages)


def task_layout(doc_id: str, path: str, ops: list, page: int) -> dict:
    from app.pdf.layout import page_layout

    return asdict(page_layout(_working_docs().get(doc_id, Path(path), ops), page))


def task_render(doc_id: str, path: str, ops: list, page: int, scale: float) -> bytes:
    from app.pdf.render import render_page_webp

    return render_page_webp(_working_docs().get(doc_id, Path(path), ops), page, scale)


def task_apply(doc_id: str, path: str, ops: list, new_op: dict) -> dict:
    return asdict(_working_docs().apply(doc_id, Path(path), ops, new_op))


def task_export(doc_id: str, path: str, ops: list) -> bytes:
    from app.pdf.inspect import open_pdf

    copy = open_pdf(_working_docs().get(doc_id, Path(path), ops).tobytes())
    try:
        copy.subset_fonts()
        return copy.tobytes(garbage=3, deflate=True)
    finally:
        copy.close()
