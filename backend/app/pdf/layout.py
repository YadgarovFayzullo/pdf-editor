import pymupdf

from app.pdf.inspect import classify_page, is_garbled
from app.pdf.types import PageLayout, SpanInfo

_DIR_EPS = 1e-3


def page_layout(doc: pymupdf.Document, index: int) -> PageLayout:
    page = doc[index]
    kind = classify_page(page)
    spans: list[SpanInfo] = []
    if kind == "text":
        data = page.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)
        for bi, block in enumerate(data["blocks"]):
            if block.get("type") != 0:
                continue
            for li, line in enumerate(block["lines"]):
                dx, dy = line["dir"]
                horizontal = abs(dx - 1) < _DIR_EPS and abs(dy) < _DIR_EPS
                for si, span in enumerate(line["spans"]):
                    spans.append(
                        SpanInfo(
                            id=f"{bi}-{li}-{si}",
                            bbox=tuple(span["bbox"]),
                            origin=tuple(span["origin"]),
                            text=span["text"],
                            font=span["font"],
                            size=span["size"],
                            color=span["color"],
                            flags=span["flags"],
                            readable=not is_garbled(span["text"]),
                            horizontal=horizontal,
                        )
                    )
    return PageLayout(
        index=index,
        width=page.rect.width,
        height=page.rect.height,
        kind=kind,
        spans=spans,
    )
