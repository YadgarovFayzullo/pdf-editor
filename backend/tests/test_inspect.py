import pytest

from app.pdf.inspect import classify_page, inspect_upload, is_garbled, open_pdf
from app.pdf.types import PdfError
from tests.fixtures.pdfs import (
    contract_pdf,
    empty_pdf,
    encrypted_pdf,
    ocr_scan_pdf,
    table_pdf,
)


def test_text_page_classified_text():
    assert classify_page(open_pdf(contract_pdf())[0]) == "text"


def test_page_with_small_logo_is_text():
    assert classify_page(open_pdf(table_pdf())[0]) == "text"


def test_ocr_scan_classified_scan():
    assert classify_page(open_pdf(ocr_scan_pdf())[0]) == "scan"


def test_empty_page_classified_empty():
    assert classify_page(open_pdf(empty_pdf())[0]) == "empty"


def test_contract_fonts_lack_uzbek_glyphs():
    import pymupdf

    doc = open_pdf(contract_pdf())
    fonts = doc[0].get_fonts()
    assert fonts
    for f in fonts:
        buf = doc.extract_font(f[0])[3]
        font = pymupdf.Font(fontbuffer=buf)
        assert not font.has_glyph(0x45E)
        assert not font.has_glyph(0x2BB)


def test_garbled_detection():
    assert is_garbled("���ab")
    assert is_garbled("x")
    assert not is_garbled("Договор № 15 от 01.03.2026")
    assert not is_garbled("oʻgʻ ўқғҳ")


def test_encrypted_requires_password():
    with pytest.raises(PdfError) as e:
        inspect_upload(encrypted_pdf(), None, 500)
    assert e.value.code == "needs_password"
    with pytest.raises(PdfError) as e:
        inspect_upload(encrypted_pdf(), "bad", 500)
    assert e.value.code == "wrong_password"
    r = inspect_upload(encrypted_pdf(), "1234", 500)
    assert not open_pdf(r.clean_bytes).needs_pass


def test_inspect_result():
    r = inspect_upload(contract_pdf(), None, 500)
    assert r.page_count == 1
    assert r.page_kinds == ["text"]


def test_broken_file():
    with pytest.raises(PdfError) as e:
        inspect_upload(b"not a pdf", None, 500)
    assert e.value.code == "broken"


def test_too_many_pages():
    with pytest.raises(PdfError) as e:
        inspect_upload(contract_pdf(), None, max_pages=0)
    assert e.value.code == "too_many_pages"
