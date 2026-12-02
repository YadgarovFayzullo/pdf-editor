import asyncio
import itertools
from concurrent.futures import ProcessPoolExecutor
from zlib import crc32


class PdfWorkers:
    """n однопроцессных пулов; один doc_id всегда в одном пуле (его кэш рабочих копий).
    n == 0 — выполнение в текущем процессе (тесты)."""

    def __init__(self, n: int):
        self.n = n
        self._pools = [ProcessPoolExecutor(max_workers=1) for _ in range(n)]
        self._rr = itertools.count()

    def _pool_for(self, doc_id: str | None) -> ProcessPoolExecutor:
        idx = next(self._rr) if doc_id is None else crc32(doc_id.encode()) 
        return self._pools[idx % self.n]

    async def run(self, doc_id: str | None, fn, *args):
        if self.n == 0:
            return fn(*args)
        return await asyncio.get_running_loop().run_in_executor(self._pool_for(doc_id), fn, *args)

    def shutdown(self) -> None:
        for p in self._pools:
            p.shutdown(wait=False, cancel_futures=True)
