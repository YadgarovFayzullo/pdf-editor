import asyncio
import itertools
import logging
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from zlib import crc32

log = logging.getLogger(__name__)


class WorkerUnavailable(Exception):
    """Воркер упал (worker_failed) или не уложился во время (timeout); пул уже заменён."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _kill(pool: ProcessPoolExecutor) -> None:
    """Убивает процессы пула (зависшая задача иначе держала бы его вечно)."""
    kill = getattr(pool, "kill_workers", None)  # Python 3.14+
    if kill is not None:
        try:
            kill()
            return
        except Exception:
            log.debug("kill_workers failed", exc_info=True)
    for proc in list((getattr(pool, "_processes", None) or {}).values()):
        try:
            proc.kill()
        except Exception:
            log.debug("cannot kill worker process", exc_info=True)


class PdfWorkers:
    """n однопроцессных пулов; один doc_id всегда в одном пуле (его кэш рабочих копий).
    n == 0 — выполнение в текущем процессе (тесты).

    Упавший процесс (segfault, OOM) переводит ProcessPoolExecutor в BrokenProcessPool
    навсегда, поэтому сломанный или зависший пул сразу заменяется новым."""

    def __init__(self, n: int, timeout: float = 90.0):
        self.n = n
        self.timeout = timeout
        self._pools = [ProcessPoolExecutor(max_workers=1) for _ in range(n)]
        self._rr = itertools.count()

    def _index(self, doc_id: str | None) -> int:
        idx = next(self._rr) if doc_id is None else crc32(doc_id.encode())
        return idx % self.n

    def _pool_for(self, doc_id: str | None) -> ProcessPoolExecutor:
        return self._pools[self._index(doc_id)]

    def _recycle(self, idx: int, pool: ProcessPoolExecutor, kill: bool) -> None:
        if self._pools[idx] is not pool:
            return  # параллельный запрос уже заменил этот пул
        self._pools[idx] = ProcessPoolExecutor(max_workers=1)
        if kill:
            _kill(pool)
        pool.shutdown(wait=False, cancel_futures=True)

    async def run(self, doc_id: str | None, fn, *args):
        if self.n == 0:
            return fn(*args)
        idx = self._index(doc_id)
        pool = self._pools[idx]
        try:
            future = asyncio.get_running_loop().run_in_executor(pool, fn, *args)
            return await asyncio.wait_for(future, self.timeout)
        except BrokenProcessPool:
            log.warning("pdf worker crashed; replacing pool %d", idx)
            self._recycle(idx, pool, kill=False)
            raise WorkerUnavailable("worker_failed")
        except TimeoutError:
            log.warning("pdf task exceeded %.0f s; killing pool %d", self.timeout, idx)
            self._recycle(idx, pool, kill=True)
            raise WorkerUnavailable("timeout")

    def shutdown(self) -> None:
        for p in self._pools:
            p.shutdown(wait=False, cancel_futures=True)
