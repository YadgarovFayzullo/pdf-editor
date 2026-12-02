import pymupdf

from app.pdf.types import InspectResult, PageKind, PdfError

_GARBLED_THRESHOLD = 0.3
_SCAN_COVERAGE = 0.9


def open_pdf(data: bytes, password: str | None = None) -> pymupdf.Document:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise PdfError("broken") from exc
    if doc.needs_pass:
        if password is None:
            doc.close()
            raise PdfError("needs_password")
        if not doc.authenticate(password):
            doc.close()
            raise PdfError("wrong_password")
    return doc


def is_garbled(text: str) -> bool:
    chars = [c for c in text if not c.isspace()]
    if not chars:
        return False
    bad = 0
    for c in chars:
        o = ord(c)
        if o == 0xFFFD or 0xE000 <= o <= 0xF8FF or o < 0x20:
            bad += 1
    if len(chars) < 2:
        return True
    return bad / len(chars) > _GARBLED_THRESHOLD


def classify_page(page: pymupdf.Page) -> PageKind:
    if not page.get_text("text").strip() and not any(
        t.get("type") == 3 for t in page.get_texttrace()
    ):
        return "empty"
    if any(t.get("type") == 3 for t in page.get_texttrace()):
        return "scan"
    page_area = page.rect.get_area()
    for img in page.get_image_info():
        rect = pymupdf.Rect(img["bbox"]) & page.rect
        if page_area and rect.get_area() / page_area >= _SCAN_COVERAGE:
            return "scan"
    return "text"


def inspect_upload(data: bytes, password: str | None, max_pages: int) -> InspectResult:
    doc = open_pdf(data, password)
    try:
        if doc.page_count > max_pages:
            raise PdfError("too_many_pages")
        try:
            kinds = [classify_page(page) for page in doc]
            clean = doc.tobytes(garbage=3, deflate=True)
        except PdfError:
            raise
        except Exception as exc:
            raise PdfError("broken") from exc
        return InspectResult(page_count=doc.page_count, page_kinds=kinds, clean_bytes=clean)
    finally:
        doc.close()
