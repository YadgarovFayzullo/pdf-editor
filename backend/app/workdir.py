"""Локальные копии оригиналов в WORK_DIR (воркеры читают их с диска).

Копия — кэш: источник истины — хранилище. Чтобы каталог не рос бесконечно,
при каждом скачивании вытесняются давно не открывавшиеся копии сверх лимита;
они скачаются снова по требованию. Давность — mtime, его освежает каждый доступ."""
import logging
import os
import uuid
from pathlib import Path

from app.storage import Storage

log = logging.getLogger(__name__)


def evict(work_dir: Path, max_bytes: int, keep: Path) -> None:
    files = []
    for p in Path(work_dir).glob("*.pdf"):
        try:
            st = p.stat()
        except FileNotFoundError:
            continue
        files.append((st.st_mtime, st.st_size, p))
    total = sum(size for _, size, _ in files)
    for _, size, p in sorted(files):
        if total <= max_bytes:
            break
        if p == keep:
            continue
        p.unlink(missing_ok=True)
        total -= size
        log.info("work dir: evicted %s", p.name)


def ensure_local(doc_id: str, key: str, storage: Storage, work_dir: Path, max_bytes: int) -> Path:
    """Путь к локальной копии; FileNotFoundError — оригинала нет в хранилище."""
    path = Path(work_dir) / f"{doc_id}.pdf"
    try:
        os.utime(path)  # отметка доступа для LRU
        return path
    except FileNotFoundError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_bytes(storage.get(key))
    os.replace(tmp, path)
    evict(path.parent, max_bytes, keep=path)
    return path
