import io

import pymupdf
from PIL import Image

MIN_SCALE, MAX_SCALE = 0.5, 3.0
WEBP_QUALITY = 80


def render_page_webp(doc: pymupdf.Document, index: int, scale: float) -> bytes:
    scale = min(max(scale, MIN_SCALE), MAX_SCALE)
    pix = doc[index].get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=WEBP_QUALITY)
    return buf.getvalue()
