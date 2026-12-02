from dataclasses import dataclass
from typing import Literal

PageKind = Literal["text", "scan", "empty"]
ErrorCode = Literal["broken", "needs_password", "wrong_password", "too_many_pages"]


class PdfError(Exception):
    def __init__(self, code: ErrorCode, message: str | None = None):
        super().__init__(message or code)
        self.code: ErrorCode = code

    def __reduce__(self):  # переживает pickle между процессами
        return (type(self), (self.code, str(self)))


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


EditErrorCode = Literal["no_room", "rotated", "not_text_page"]


@dataclass(frozen=True)
class SpanEdit:
    page: int
    bbox: tuple[float, float, float, float]
    origin: tuple[float, float]
    font: str
    size: float
    color: int
    flags: int
    readable: bool
    new_text: str

    def to_dict(self) -> dict:
        return {
            "page": self.page,
            "bbox": list(self.bbox),
            "origin": list(self.origin),
            "font": self.font,
            "size": self.size,
            "color": self.color,
            "flags": self.flags,
            "readable": self.readable,
            "new_text": self.new_text,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "SpanEdit":
        return cls(
            page=int(d["page"]),
            bbox=tuple(float(v) for v in d["bbox"]),
            origin=tuple(float(v) for v in d["origin"]),
            font=str(d["font"]),
            size=float(d["size"]),
            color=int(d["color"]),
            flags=int(d["flags"]),
            readable=bool(d["readable"]),
            new_text=str(d["new_text"]),
        )

    @classmethod
    def from_span(cls, page: int, s: SpanInfo, new_text: str) -> "SpanEdit":
        return cls(
            page=page,
            bbox=s.bbox,
            origin=s.origin,
            font=s.font,
            size=s.size,
            color=s.color,
            flags=s.flags,
            readable=s.readable,
            new_text=new_text,
        )


@dataclass(frozen=True)
class EditResult:
    font_replaced: bool
    scale: float


class EditError(Exception):
    def __init__(self, code: EditErrorCode, message: str | None = None):
        super().__init__(message or code)
        self.code: EditErrorCode = code

    def __reduce__(self):
        return (type(self), (self.code, str(self)))
