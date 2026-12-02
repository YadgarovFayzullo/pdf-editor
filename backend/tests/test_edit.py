from dataclasses import replace
from pathlib import Path

import pymupdf
import pytest

from app.pdf.edit import apply_span_edit
from app.pdf.fonts import FontRegistry
from app.pdf.inspect import open_pdf
from app.pdf.layout import page_layout
from app.pdf.types import EditError, SpanEdit
from tests.fixtures.pdfs import FONTS, contract_pdf, rotated_pdf, table_pdf

REG = FontRegistry(Path(__file__).resolve().parents[1] / "fonts")


def find_span(doc, text):
    for s in page_layout(doc, 0).spans:
        if text in s.text:
            return s
    raise AssertionError(f"span {text!r} not found")


def make_edit(doc, old_text, new_text):
    return SpanEdit.from_span(0, find_span(doc, old_text), new_text)


def edit_span(pdf_bytes, old_text, new_text):
    doc = open_pdf(pdf_bytes)
    res = apply_span_edit(doc, make_edit(doc, old_text, new_text), REG)
    return open_pdf(doc.tobytes()), res


ORIGINAL = find_span(open_pdf(contract_pdf()), "от 01.03.2026")


def tight_row_pdf() -> bytes:
    """Строка из двух фрагментов, второй вплотную за первым — справа места нет."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_font(fontname="NS", fontfile=str(FONTS / "NotoSans-Regular.ttf"))
    first = "Сумма 100"
    width = pymupdf.Font(fontfile=str(FONTS / "NotoSans-Regular.ttf")).text_length(first, fontsize=12)
    page.insert_text((72, 100), first, fontname="NS", fontsize=12)
    # другой цвет — отдельный фрагмент, а не продолжение первого
    page.insert_text((72 + width + 2, 100), "руб.", fontname="NS", fontsize=12, color=(0.8, 0, 0))
    return doc.tobytes()


def test_replace_keeps_style_and_text():
    doc, res = edit_span(contract_pdf(), "от 01.03.2026", "от 02.03.2026")
    assert "от 02.03.2026" in doc[0].get_text() and "01.03.2026" not in doc[0].get_text()
    s = find_span(doc, "от 02.03.2026")
    assert abs(s.size - ORIGINAL.size) < 0.01 and s.color == ORIGINAL.color and res.scale == 1.0


def test_neighbor_span_untouched():
    doc, _ = edit_span(contract_pdf(), "от 01.03.2026", "от 9.9.2026")
    text = doc[0].get_text()
    assert "Договор № 15" in text
    assert "Toshkent shahri" in text


def test_missing_glyph_uses_fallback_no_tofu():
    doc, res = edit_span(contract_pdf(), "Toshkent shahri", "Toshkent oʻgʻ ўқ")
    assert res.font_replaced
    text = doc[0].get_text()
    assert "Toshkent oʻgʻ ўқ" in text
    assert "�" not in text


def test_images_and_lines_survive():
    before = open_pdf(table_pdf())
    doc, _ = edit_span(table_pdf(), "Сумма: 1 000 000", "Сумма: 2 000 000")
    assert len(doc[0].get_images()) == len(before[0].get_images())
    assert len(doc[0].get_drawings()) == len(before[0].get_drawings())
    assert "Сумма: 2 000 000" in doc[0].get_text()


def test_slightly_longer_text_is_compressed():
    doc, res = edit_span(tight_row_pdf(), "Сумма 100", "Сумма 1001")  # ~10 % шире
    assert 0.85 <= res.scale < 1
    text = doc[0].get_text()
    assert "Сумма 1001" in text and "руб." in text
    new = find_span(doc, "Сумма 1001")
    assert new.bbox[2] <= find_span(doc, "руб.").bbox[0] + 0.5


def test_much_longer_text_refused():
    doc = open_pdf(tight_row_pdf())
    before = doc.tobytes(no_new_id=True)
    with pytest.raises(EditError) as exc:
        apply_span_edit(doc, make_edit(doc, "Сумма 100", "Сумма 100 200 300"), REG)
    assert exc.value.code == "no_room"
    assert doc.tobytes(no_new_id=True) == before


def test_rotated_refused():
    doc = open_pdf(rotated_pdf())
    before = doc.tobytes(no_new_id=True)
    with pytest.raises(EditError) as exc:
        apply_span_edit(doc, make_edit(doc, "Vertical", "Horizontal"), REG)
    assert exc.value.code == "rotated"
    assert doc.tobytes(no_new_id=True) == before


def test_not_text_page_refused():
    doc = pymupdf.open()
    doc.new_page()
    edit = SpanEdit(0, (72, 85, 120, 104), (72, 100), "helv", 14, 0, 0, True, "x")
    with pytest.raises(EditError) as exc:
        apply_span_edit(doc, edit, REG)
    assert exc.value.code == "not_text_page"


def test_unreadable_span_forces_fallback():
    doc = open_pdf(contract_pdf())
    edit = replace(make_edit(doc, "от 01.03.2026", "от 03.01.2026"), readable=False)
    res = apply_span_edit(doc, edit, REG)
    assert res.font_replaced
    assert "от 03.01.2026" in open_pdf(doc.tobytes())[0].get_text()


def test_empty_text_deletes_span():
    doc, res = edit_span(contract_pdf(), "от 01.03.2026", "")
    text = doc[0].get_text()
    assert "01.03.2026" not in text
    assert "Договор № 15" in text and "Toshkent shahri" in text


def test_span_edit_dict_roundtrip():
    edit = make_edit(open_pdf(contract_pdf()), "от 01.03.2026", "x")
    assert SpanEdit.from_dict(edit.to_dict()) == edit


@pytest.mark.parametrize(
    "boxes",
    [
        {"CropBox": "[20 30 580 800]", "Rotate": "90"},
        {"CropBox": "[20 30 580 800]"},
        {"MediaBox": "[40 50 635 892]", "Rotate": "270"},
    ],
)
def test_fallback_keeps_position_on_rotated_and_cropped_pages(boxes):
    src = open_pdf(contract_pdf())
    doc = pymupdf.open()
    doc.insert_pdf(src)
    for key, value in boxes.items():
        doc.xref_set_key(doc[0].xref, key, value)
    doc = open_pdf(doc.tobytes())
    s = find_span(doc, "Toshkent shahri")
    res = apply_span_edit(doc, SpanEdit.from_span(0, s, "Toshkent ўқ"), REG)
    assert res.font_replaced
    saved = open_pdf(doc.tobytes())
    new = find_span(saved, "Toshkent ўқ")
    assert new.horizontal
    assert abs(new.origin[0] - s.origin[0]) < 0.01 and abs(new.origin[1] - s.origin[1]) < 0.01
    assert saved[0].rotation == int(boxes.get("Rotate", 0))
    for key, value in boxes.items():
        assert saved.xref_get_key(saved[0].xref, key)[1] == value


def test_fallback_not_affected_by_leaked_graphics_state():
    doc = open_pdf(contract_pdf())
    page = doc[0]
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, b"2 0 0 2 50 50 cm")  # без q/Q
    doc.xref_set_key(page.xref, "Contents", f"[{' '.join(f'{x} 0 R' for x in page.get_contents())} {xref} 0 R]")
    doc = open_pdf(doc.tobytes())
    s = find_span(doc, "Toshkent shahri")
    apply_span_edit(doc, SpanEdit.from_span(0, s, "Toshkent ўқ"), REG)
    new = find_span(open_pdf(doc.tobytes()), "Toshkent ўқ")
    assert abs(new.origin[0] - s.origin[0]) < 0.01 and abs(new.size - s.size) < 0.01


def test_links_survive_edit():
    src = open_pdf(contract_pdf())
    src.new_page()
    page = src[0]
    on_span = find_span(src, "от 01.03.2026").bbox
    page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(on_span), "uri": "https://example.com/a"})
    page.insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(72, 300, 200, 320), "page": 1,
                      "to": pymupdf.Point(0, 0)})
    doc, _ = edit_span(src.tobytes(), "от 01.03.2026", "от 02.03.2026")
    links = sorted(doc[0].get_links(), key=lambda l: l["kind"])
    assert len(links) == 2
    goto, uri = (links[0], links[1]) if links[0]["kind"] == pymupdf.LINK_GOTO else (links[1], links[0])
    assert uri["uri"] == "https://example.com/a" and abs(uri["from"] - pymupdf.Rect(on_span)) < 0.5
    assert goto["page"] == 1 and abs(goto["from"] - pymupdf.Rect(72, 300, 200, 320)) < 0.5
