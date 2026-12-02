from app.pdf.inspect import open_pdf
from app.pdf.fonts import resolve_font
from tests.fixtures.pdfs import base14_pdf, contract_pdf


def span_font_of(page, text):
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                if span["text"] == text:
                    return span["font"]
    raise AssertionError(text)


def test_fallback_fonts_cover_languages(reg):
    for flags in (0, 2, 4, 8, 16, 20):
        _, f = reg.fallback(flags)
        assert reg.covers(f, "oʻgʻ Oʻ Gʻ ўқғҳ ЎҚҒҲ Ёё № Hello 0123")


def test_cmapless_subset_is_replaced(reg):
    page = open_pdf(contract_pdf())[0]
    f, replaced = resolve_font(page, span_font_of(page, "от 01.03.2026"), "от 02.03.2026", 4, reg)
    assert replaced
    assert "Serif" in f.name


def test_full_embedded_font_reused_and_written(reg):
    import pymupdf
    from pathlib import Path

    fonts = Path(__file__).resolve().parents[1] / "fonts"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_font(fontname="NSM", fontfile=str(fonts / "NotoSansMono-Regular.ttf"))
    page.insert_text((72, 100), "Code 123", fontname="NSM", fontsize=14)
    doc = open_pdf(doc.tobytes())
    page = doc[0]
    before = {e[3].split("+")[-1] for e in page.get_fonts(full=True)}
    name = span_font_of(page, "Code 123")
    f, replaced = resolve_font(page, name, "Code 456", 8, reg)
    assert not replaced
    tw = pymupdf.TextWriter(page.rect)
    tw.append((72, 200), "Code 456", font=f, fontsize=14)
    tw.write_text(page)
    doc2 = open_pdf(doc.tobytes())
    after = {e[3].split("+")[-1] for e in doc2[0].get_fonts(full=True)}
    assert len(after) == len(before) == 1
    assert "Code 456" in doc2[0].get_text()


def test_mono_span_falls_back_to_mono(reg):
    page = open_pdf(contract_pdf())[0]
    f, replaced = resolve_font(page, span_font_of(page, "Toshkent shahri"), "x", 8, reg, force_fallback=True)
    assert replaced and "Mono" in f.name


def test_embedded_subset_replaced_when_glyph_missing(reg):
    page = open_pdf(contract_pdf())[0]
    _, replaced = resolve_font(page, span_font_of(page, "Toshkent shahri"), "Toshkent oʻ", 4, reg)
    assert replaced


def test_base14_cyrillic_falls_back(reg):
    page = open_pdf(base14_pdf())[0]
    _, replaced = resolve_font(page, span_font_of(page, "Hello"), "Привет", 0, reg)
    assert replaced


def test_force_fallback(reg):
    page = open_pdf(contract_pdf())[0]
    _, replaced = resolve_font(
        page, span_font_of(page, "от 01.03.2026"), "от 02.03.2026", 4, reg, force_fallback=True
    )
    assert replaced


def test_fallback_without_glyphs_raises_unsupported_chars(reg):
    import pytest

    from app.pdf.types import EditError

    page = open_pdf(contract_pdf())[0]
    for text in ("от 02.03 😀", "合同"):
        with pytest.raises(EditError) as ei:
            resolve_font(page, span_font_of(page, "от 01.03.2026"), text, 4, reg)
        assert ei.value.code == "unsupported_chars"
