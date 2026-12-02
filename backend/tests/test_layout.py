from app.pdf.inspect import open_pdf
from app.pdf.layout import page_layout
from tests.fixtures.pdfs import contract_pdf, ocr_scan_pdf, rotated_pdf


def test_layout_contract_spans():
    lay = page_layout(open_pdf(contract_pdf()), 0)
    texts = [s.text for s in lay.spans]
    assert "Договор № 15" in texts[0] and "от 01.03.2026" in " ".join(texts)
    assert all(s.horizontal and s.readable for s in lay.spans)


def test_layout_rotated_marked():
    assert not page_layout(open_pdf(rotated_pdf()), 0).spans[0].horizontal


def test_layout_scan_has_no_spans():
    assert page_layout(open_pdf(ocr_scan_pdf()), 0).spans == []
