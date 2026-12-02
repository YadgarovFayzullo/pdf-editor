"""Кэш рабочих копий документа: оригинал + применённые операции."""
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from app.pdf.edit import apply_span_edit
from app.pdf.fonts import FontRegistry
from app.pdf.inspect import open_pdf
from app.pdf.types import EditResult, SpanEdit

CHECKPOINT_EVERY = 20
KEEP_CHECKPOINTS = 2  # каждый — полная копия PDF в памяти воркера
# backend/app/pdf/replay.py -> backend/fonts (не зависит от CWD)
FONTS_DIR = Path(__file__).resolve().parents[2] / "fonts"


@dataclass
class _Entry:
    doc: pymupdf.Document
    applied: list[dict]  # операции, по которым построен doc
    checkpoints: dict[int, bytes] = field(default_factory=dict)  # n -> tobytes() после n операций
    chain: list[dict] = field(default_factory=list)  # цепочка, с которой согласованы чекпойнты


def _lcp(a: list[dict], b: list[dict]) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


class WorkingDocs:
    """LRU по doc_id. Состояние документа — функция списка операций, поэтому
    сравниваются только тела операций (id операций не важны)."""

    def __init__(self, max_docs: int = 8, reg: FontRegistry | None = None):
        self.max_docs = max_docs
        self.reg = reg or FontRegistry(FONTS_DIR)
        self._entries: OrderedDict[str, _Entry] = OrderedDict()

    def _apply(self, entry: _Entry, op: dict) -> EditResult:
        res = apply_span_edit(entry.doc, SpanEdit.from_dict(op), self.reg)
        entry.applied.append(op)
        n = len(entry.applied)
        if n % CHECKPOINT_EVERY == 0:
            entry.checkpoints[n] = entry.doc.tobytes()
            for old in sorted(entry.checkpoints)[:-KEEP_CHECKPOINTS]:
                del entry.checkpoints[old]
            entry.chain = list(entry.applied)
        return res

    def drop(self, doc_id: str) -> None:
        entry = self._entries.pop(doc_id, None)
        if entry is not None:
            entry.doc.close()

    def _build(self, doc_id: str, original_path: Path, dicts: list[dict], old: _Entry | None) -> _Entry:
        cps: dict[int, bytes] = {}
        chain: list[dict] = []
        if old is not None:
            keep = _lcp(old.chain, dicts)
            cps = {n: b for n, b in old.checkpoints.items() if n <= keep}
            chain = old.chain[:keep]
        usable = [n for n in cps if n <= len(dicts)]
        start = max(usable, default=0)
        data = cps[start] if start else original_path.read_bytes()
        entry = _Entry(doc=open_pdf(data), applied=list(dicts[:start]), checkpoints=cps, chain=chain)
        try:
            for op in dicts[start:]:
                self._apply(entry, op)
        except BaseException:
            entry.doc.close()
            raise
        return entry

    def _evict(self) -> None:
        while len(self._entries) > self.max_docs:
            _, entry = self._entries.popitem(last=False)
            entry.doc.close()

    def get(self, doc_id: str, original_path: Path, ops: list[tuple[int, dict]]) -> pymupdf.Document:
        dicts = [d for _, d in ops]
        entry = self._entries.get(doc_id)
        if entry is not None and entry.applied == dicts[: len(entry.applied)]:
            try:
                for op in dicts[len(entry.applied):]:
                    self._apply(entry, op)
            except BaseException:
                self.drop(doc_id)
                raise
        else:
            built = self._build(doc_id, original_path, dicts, entry)
            if entry is not None:
                entry.doc.close()
            entry = self._entries[doc_id] = built
        self._entries.move_to_end(doc_id)
        self._evict()
        return entry.doc

    def apply(
        self, doc_id: str, original_path: Path, ops: list[tuple[int, dict]], new_op: dict
    ) -> EditResult:
        """Применяет новую операцию к рабочей копии. На ЛЮБОЙ ошибке копия
        выбрасывается (apply_span_edit мог изменить её до сбоя) и пересоберётся
        из оригинала/чекпойнта; кэш продвигается только при успехе."""
        self.get(doc_id, original_path, ops)
        entry = self._entries[doc_id]
        try:
            return self._apply(entry, new_op)
        except BaseException:
            self.drop(doc_id)
            raise
