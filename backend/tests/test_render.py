import io

from PIL import Image

from app.pdf.inspect import open_pdf
from app.pdf.render import render_page_webp
from tests.fixtures.pdfs import contract_pdf


def test_render_returns_webp():
    assert render_page_webp(open_pdf(contract_pdf()), 0, 1.5)[:4] == b"RIFF"


def _width(scale):
    return Image.open(io.BytesIO(render_page_webp(open_pdf(contract_pdf()), 0, scale))).width


def test_render_scale_clamped():
    assert _width(10) == _width(3.0)
    assert _width(0.01) == _width(0.5)
