"""Точечная правка одного фрагмента текста на странице."""
from contextlib import contextmanager

import pymupdf

from app.pdf.fonts import FontRegistry, resolve_font
from app.pdf.inspect import classify_page
from app.pdf.layout import page_layout
from app.pdf.samefont import isolate_contents, page_box, plan_same_font, to_pdf_point, write_same_font
from app.pdf.types import EditError, EditResult, SpanEdit, SpanInfo

MIN_SCALE = 0.85
_NEIGHBOR_GAP = 1.0  # pt до фрагмента справа
_PAGE_MARGIN = 18.0  # pt до правого края, если справа никого
_SHRINK_X = 0.5  # pt с каждого края bbox при закрашивании
_SHRINK_Y = 0.15  # доля высоты bbox с каждого края


def _overlap(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """Доля вертикального перекрытия меньшего из двух bbox."""
    inter = min(a[3], b[3]) - max(a[1], b[1])
    h = min(a[3] - a[1], b[3] - b[1])
    return inter / h if h > 0 else 0.0


def _same_line(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return _overlap(a, b) > 0.5


def _covers(span: SpanInfo, bbox: tuple[float, ...]) -> bool:
    x_inter = min(span.bbox[2], bbox[2]) - max(span.bbox[0], bbox[0])
    return x_inter > 0 and _overlap(span.bbox, bbox) > 0.5


def _available_width(spans: list[SpanInfo], bbox: tuple[float, ...], page_width: float) -> float:
    right = page_width - _PAGE_MARGIN
    for s in spans:
        if s.bbox[0] >= bbox[2] - _NEIGHBOR_GAP and _same_line(s.bbox, bbox) and s.text.strip():
            right = min(right, s.bbox[0] - _NEIGHBOR_GAP)
    return right - bbox[0]


def _rgb(color: int) -> tuple[float, float, float]:
    return ((color >> 16) & 255) / 255, ((color >> 8) & 255) / 255, (color & 255) / 255


@contextmanager
def _plain_geometry(page: pymupdf.Page):
    """Временно: MediaBox от (0, 0), без CropBox и /Rotate.

    TextWriter.write_text ставит текст мимо на страницах с /Rotate и со
    сдвинутым CropBox (берёт смещение CropBox в координатах MuPDF вместо PDF).
    Контент страницы пишется в абсолютных координатах PDF, поэтому на время
    записи страница приводится к простой геометрии, а потом ключи
    возвращаются как были (в том числе унаследованные — удалением своих).
    """
    doc = page.parent
    keys = ("MediaBox", "CropBox", "Rotate")
    saved = {k: doc.xref_get_key(page.xref, k) for k in keys}
    media = page_box(doc, page.xref, "MediaBox") or [0.0, 0.0, 612.0, 792.0]
    doc.xref_set_key(page.xref, "MediaBox", f"[0 0 {max(media[2], 1)} {max(media[3], 1)}]")
    doc.xref_set_key(page.xref, "CropBox", "null")
    doc.xref_set_key(page.xref, "Rotate", "0")
    try:
        yield media[3] if media[3] > 0 else 1
    finally:
        for k, (kind, val) in saved.items():
            if kind == "xref":
                val = f"{val.split()[0]} 0 R"
            doc.xref_set_key(page.xref, k, val)  # "null" удаляет ключ


def _write_fallback(
    page: pymupdf.Page, font: pymupdf.Font, text: str, edit: SpanEdit, scale: float
) -> None:
    isolate_contents(page)
    x, y = to_pdf_point(page, edit.origin)
    with _plain_geometry(page) as height:
        origin = pymupdf.Point(x, height - y)
        tw = pymupdf.TextWriter(page.rect, color=_rgb(edit.color))
        tw.append(origin, text, font=font, fontsize=edit.size)
        tw.write_text(page, morph=(origin, pymupdf.Matrix(scale, 1)))


def _restore_links(page: pymupdf.Page, links: list[dict]) -> None:
    for link in links:
        link = {k: v for k, v in link.items() if k not in ("xref", "id")}
        page.insert_link(link)


def apply_span_edit(doc: pymupdf.Document, edit: SpanEdit, reg: FontRegistry) -> EditResult:
    """Заменяет текст фрагмента edit на edit.new_text; изменяет doc на месте.

    Все проверки — до первого изменения документа: при EditError doc не тронут.
    """
    page = doc[edit.page]
    if classify_page(page) != "text":
        raise EditError("not_text_page")
    layout = page_layout(doc, edit.page)
    if any(not s.horizontal and _covers(s, edit.bbox) for s in layout.spans):
        raise EditError("rotated")

    text = edit.new_text
    plan = plan_same_font(page, edit.font, text) if edit.readable else None
    font = None
    if plan is not None:
        width, replaced = plan.width * edit.size, False
    else:
        font, replaced = resolve_font(page, edit.font, text, edit.flags, reg, force_fallback=not edit.readable)
        width = font.text_length(text, fontsize=edit.size)

    # координаты get_text — неповёрнутая страница, поэтому ширина CropBox, а не page.rect
    available = _available_width(layout.spans, edit.bbox, page.cropbox.width)
    scale = 1.0
    if width > available:
        scale = available / width if available > 0 else 0.0
        if scale < MIN_SCALE:
            raise EditError("no_room")

    x0, y0, x1, y1 = edit.bbox
    dy = (y1 - y0) * _SHRINK_Y
    rect = pymupdf.Rect(x0 + _SHRINK_X, y0 + dy, x1 - _SHRINK_X, y1 - dy)
    # apply_redactions удаляет все ссылки, задевающие rect, — вернём их после записи
    links = [link for link in page.get_links() if pymupdf.Rect(link["from"]).intersects(rect)]
    page.add_redact_annot(rect, fill=False)
    page.apply_redactions(
        images=pymupdf.PDF_REDACT_IMAGE_NONE,
        graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
    )
    if plan is not None and text:
        write_same_font(page, plan, edit.origin, edit.size, edit.color, scale)
    elif text:
        _write_fallback(page, font, text, edit, scale)
    _restore_links(page, links)
    return EditResult(font_replaced=replaced, scale=scale)
