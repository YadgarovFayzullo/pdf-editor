import pytest

from app.storage import LocalStorage


def test_local_storage_roundtrip(tmp_path):
    s = LocalStorage(tmp_path)
    s.put("pdfs/a.pdf", b"%PDF-1.7")
    assert s.get("pdfs/a.pdf") == b"%PDF-1.7"
    s.delete("pdfs/a.pdf")
    with pytest.raises(FileNotFoundError):
        s.get("pdfs/a.pdf")


def test_local_storage_rejects_traversal(tmp_path):
    with pytest.raises(ValueError):
        LocalStorage(tmp_path).put("../x", b"")
