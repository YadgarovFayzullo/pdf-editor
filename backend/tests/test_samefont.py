from pathlib import Path

import pymupdf

from app.pdf.edit import apply_span_edit
from app.pdf.fonts import FontRegistry
from app.pdf.inspect import open_pdf
from app.pdf.layout import page_layout
from app.pdf.samefont import plan_same_font
from app.pdf.types import SpanEdit
from tests.fixtures.pdfs import contract_pdf, table_pdf

REG = FontRegistry(Path(__file__).resolve().parents[1] / "fonts")


def span(doc, text, page=0):
    for s in page_layout(doc, page).spans:
        if text in s.text:
            return s
    raise AssertionError(f"span {text!r} not found")


def font_names(doc, page=0):
    return sorted(e[3] for e in doc[page].get_fonts(full=True))


def ink(doc, rect, page=0):
    """Доля тёмных пикселей в прямоугольнике (0..1)."""
    pix = doc[page].get_pixmap(dpi=144, clip=pymupdf.Rect(rect), colorspace=pymupdf.csGRAY)
    dark = sum(1 for b in pix.samples if b < 128)
    return dark / max(1, len(pix.samples))


def test_same_font_reuses_embedded_subset():
    doc = open_pdf(contract_pdf())
    fonts_before = font_names(doc)
    s = span(doc, "от 01.03.2026")
    res = apply_span_edit(doc, SpanEdit.from_span(0, s, "от 03.01.2026"), REG)
    assert res.font_replaced is False and res.scale == 1.0
    saved = open_pdf(doc.tobytes(garbage=3, deflate=True))
    assert font_names(saved) == fonts_before
    assert len(saved[0].get_fonts()) == len(fonts_before)
    assert "от 03.01.2026" in saved[0].get_text()
    assert "01.03.2026" not in saved[0].get_text()
    new = span(saved, "от 03.01.2026")
    assert new.font == s.font and abs(new.size - s.size) < 0.01
    assert abs(new.origin[0] - s.origin[0]) < 0.01 and abs(new.origin[1] - s.origin[1]) < 0.01


def test_same_font_renders_glyphs_not_blank():
    doc = open_pdf(contract_pdf())
    s = span(doc, "от 01.03.2026")
    original_ink = ink(doc, s.bbox)
    apply_span_edit(doc, SpanEdit.from_span(0, s, "от 03.01.2026"), REG)
    saved = open_pdf(doc.tobytes())
    new_ink = ink(saved, span(saved, "от 03.01.2026").bbox)
    assert new_ink > 0.05
    assert abs(new_ink - original_ink) / original_ink < 0.3  # те же глифы, другой порядок


def test_same_font_missing_char_falls_back():
    doc = open_pdf(contract_pdf())
    s = span(doc, "Toshkent shahri")
    # ў есть в ToUnicode подмножества, но глиф из программы шрифта выброшен
    assert plan_same_font(doc[0], s.font, "Toshkent ў") is None
    res = apply_span_edit(doc, SpanEdit.from_span(0, s, "Toshkent ў"), REG)
    assert res.font_replaced is True
    saved = open_pdf(doc.tobytes())
    assert "Toshkent ў" in saved[0].get_text()
    assert ink(saved, span(saved, "Toshkent ў").bbox) > 0.03


def test_plan_has_codes_and_width():
    doc = open_pdf(contract_pdf())
    s = span(doc, "от 01.03.2026")
    plan = plan_same_font(doc[0], s.font, "от 01.03.2026")
    assert plan is not None
    assert plan.code_bytes == 2 and len(plan.codes) == len("от 01.03.2026")
    width = plan.width * s.size
    assert abs(width - (s.bbox[2] - s.bbox[0])) < 0.5


def test_full_embedded_font_same_resource():
    doc = open_pdf(table_pdf())
    fonts_before = font_names(doc)
    s = span(doc, "Сумма: 1 000 000")
    res = apply_span_edit(doc, SpanEdit.from_span(0, s, "Сумма: 2 000 000"), REG)
    assert res.font_replaced is False
    saved = open_pdf(doc.tobytes(garbage=3))
    assert font_names(saved) == fonts_before
    assert "Сумма: 2 000 000" in saved[0].get_text()


def test_same_font_on_rotated_cropped_page():
    """Координаты: /Rotate, сдвинутые MediaBox/CropBox — текст встаёт на старое место."""
    src = open_pdf(contract_pdf())
    doc = pymupdf.open()
    doc.insert_pdf(src)
    page = doc[0]
    doc.xref_set_key(page.xref, "MediaBox", "[0 0 595 842]")
    doc.xref_set_key(page.xref, "CropBox", "[20 30 580 800]")
    doc.xref_set_key(page.xref, "Rotate", "90")
    doc = open_pdf(doc.tobytes())
    s = span(doc, "от 01.03.2026")
    res = apply_span_edit(doc, SpanEdit.from_span(0, s, "от 03.01.2026"), REG)
    assert res.font_replaced is False
    saved = open_pdf(doc.tobytes())
    new = span(saved, "от 03.01.2026")
    assert abs(new.origin[0] - s.origin[0]) < 0.01 and abs(new.origin[1] - s.origin[1]) < 0.01
    assert "01.03.2026" not in saved[0].get_text()


def test_graphics_state_does_not_leak():
    """Незакрытый cm/цвет в исходном контенте не сдвигает и не перекрашивает новый текст."""
    doc = open_pdf(contract_pdf())
    page = doc[0]
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    # без q/Q: состояние меняется и до, и после отрисовки прямоугольника
    doc.update_stream(
        xref, b"1 0 0 rg 3 Tr 5 Tc /GS0 gs 0.5 0 0 0.5 300 300 cm 0 0 1 rg 0 0 20 20 re f 2 0 0 2 50 50 cm"
    )
    doc.xref_set_key(page.xref, "Contents", f"[{' '.join(f'{x} 0 R' for x in page.get_contents())} {xref} 0 R]")
    res = int(doc.xref_get_key(page.xref, "Resources")[1].split()[0])
    doc.xref_set_key(res, "ExtGState", "<</GS0 <</ca 0.1>>>>")
    doc = open_pdf(doc.tobytes())
    s = span(doc, "от 01.03.2026")
    apply_span_edit(doc, SpanEdit.from_span(0, s, "от 03.01.2026"), REG)
    saved = open_pdf(doc.tobytes())
    new = span(saved, "от 03.01.2026")
    assert abs(new.origin[0] - s.origin[0]) < 0.01 and abs(new.origin[1] - s.origin[1]) < 0.01
    assert new.color == s.color and abs(new.size - s.size) < 0.01
    assert ink(saved, new.bbox) > 0.05


def test_same_font_when_span_was_sole_user_of_font():
    """Редакция выбрасывает из /Resources шрифт без пользователей — ресурс возвращается."""
    doc = open_pdf(contract_pdf())
    fonts_before = font_names(doc)
    s = span(doc, "Договор № 15")  # единственный фрагмент жирным
    res = apply_span_edit(doc, SpanEdit.from_span(0, s, "Договор № 51"), REG)
    assert res.font_replaced is False
    saved = open_pdf(doc.tobytes(garbage=3))
    assert font_names(saved) == fonts_before
    new = span(saved, "Договор № 51")
    assert new.font == s.font
    assert ink(saved, new.bbox) > 0.05
