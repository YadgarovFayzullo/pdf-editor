import os

from app.storage import LocalStorage
from app.workdir import ensure_local, evict


def _file(d, name, size, mtime):
    p = d / name
    p.write_bytes(b"x" * size)
    os.utime(p, (mtime, mtime))
    return p


def test_evict_removes_least_recently_used_until_under_cap(tmp_path):
    a = _file(tmp_path, "a.pdf", 400, 100)
    b = _file(tmp_path, "b.pdf", 400, 200)
    c = _file(tmp_path, "c.pdf", 400, 300)
    tmp = _file(tmp_path, "c.pdf.123.tmp", 400, 50)  # чужая загрузка в процессе — не трогаем
    evict(tmp_path, 900, keep=a)
    assert a.exists() and not b.exists() and c.exists() and tmp.exists()


def test_evict_never_removes_keep_even_if_over_cap(tmp_path):
    a = _file(tmp_path, "a.pdf", 1000, 100)
    evict(tmp_path, 10, keep=a)
    assert a.exists()


def test_ensure_local_downloads_touches_and_evicts(tmp_path):
    storage = LocalStorage(tmp_path / "st")
    work = tmp_path / "work"
    for name in ("old", "new"):
        storage.put(f"docs/{name}/original.pdf", b"p" * 600)
    old = ensure_local("old", "docs/old/original.pdf", storage, work, 1000)
    os.utime(old, (1, 1))
    ensure_local("old", "docs/old/original.pdf", storage, work, 1000)  # доступ освежает метку
    assert old.stat().st_mtime > 1
    os.utime(old, (1, 1))
    new = ensure_local("new", "docs/new/original.pdf", storage, work, 1000)
    assert new.read_bytes() == b"p" * 600 and not old.exists()
    # вытесненная копия скачивается заново по требованию
    assert ensure_local("old", "docs/old/original.pdf", storage, work, 2000).exists()
