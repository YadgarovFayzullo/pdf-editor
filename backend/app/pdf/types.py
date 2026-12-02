from dataclasses import dataclass
from typing import Literal

PageKind = Literal["text", "scan", "empty"]
ErrorCode = Literal["broken", "needs_password", "wrong_password", "too_many_pages"]


class PdfError(Exception):
    def __init__(self, code: ErrorCode, message: str | None = None):
        super().__init__(message or code)
        self.code: ErrorCode = code


@dataclass(frozen=True)
class InspectResult:
    page_count: int
    page_kinds: list[PageKind]
    clean_bytes: bytes


@dataclass(frozen=True)
class SpanInfo:
    id: str  # f"{block}-{line}-{span}", стабилен только внутри одной ревизии
    bbox: tuple[float, float, float, float]
    origin: tuple[float, float]
    text: str
    font: str
    size: float
    color: int
    flags: int
    readable: bool  # not is_garbled(text)
    horizontal: bool  # line["dir"] ≈ (1, 0)


@dataclass(frozen=True)
class PageLayout:
    index: int
    width: float
    height: float
    kind: PageKind
    spans: list[SpanInfo]
