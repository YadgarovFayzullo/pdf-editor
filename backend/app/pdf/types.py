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
