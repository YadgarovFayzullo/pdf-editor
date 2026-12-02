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


def test_embedded_subset_reused_when_covers(reg):
    page = open_pdf(contract_pdf())[0]
    f, replaced = resolve_font(page, span_font_of(page, "от 01.03.2026"), "от 02.03.2026", 4, reg)
    assert not replaced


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


def test_resolved_font_usable_with_textwriter(reg):
    import pymupdf

    page = open_pdf(contract_pdf())[0]
    f, _ = resolve_font(page, span_font_of(page, "от 01.03.2026"), "от 02.03.2026", 4, reg)
    pymupdf.TextWriter(page.rect).append((72, 200), "от 02.03.2026", font=f, fontsize=14)
