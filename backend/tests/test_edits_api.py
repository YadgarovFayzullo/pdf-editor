import pytest

from app.pdf.inspect import open_pdf
from tests.fixtures.pdfs import contract_pdf, ocr_scan_pdf


def _upload(c, data=None, name="c.pdf"):
    r = c.post("/documents", files={"file": (name, data or contract_pdf(), "application/pdf")})
    assert r.status_code == 201
    return r.json()["id"]


@pytest.fixture
def doc_id(user_client):
    return _upload(user_client)


def spans(c, doc_id, page=0):
    return c.get(f"/documents/{doc_id}/pages/{page}/layout").json()["spans"]


def span_by_text(c, doc_id, page, text):
    return next(s for s in spans(c, doc_id, page) if s["text"] == text)


def rev(c, doc_id):
    return c.get(f"/documents/{doc_id}").json()["revision"]


def edit(c, doc_id, span, new_text, page=0, revision=None):
    revision = rev(c, doc_id) if revision is None else revision
    return c.post(
        f"/documents/{doc_id}/edits",
        json={"page": page, "span": span, "new_text": new_text, "revision": revision},
    )


def undo(c, doc_id, revision=None):
    revision = rev(c, doc_id) if revision is None else revision
    return c.post(f"/documents/{doc_id}/undo", json={"revision": revision})


def redo(c, doc_id, revision=None):
    revision = rev(c, doc_id) if revision is None else revision
    return c.post(f"/documents/{doc_id}/redo", json={"revision": revision})


def downloaded_text(c, doc_id):
    d = open_pdf(c.get(f"/documents/{doc_id}/download").content)
    return d[0].get_text()


def test_edit_then_download_contains_new_text(user_client, doc_id):
    span = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    r = edit(user_client, doc_id, span, "от 05.03.2026")
    assert r.status_code == 200 and r.json()["revision"] == 1
    assert set(r.json()) == {"revision", "font_replaced", "scale"}
    assert "от 05.03.2026" in downloaded_text(user_client, doc_id)
    d = user_client.get(f"/documents/{doc_id}").json()
    assert d["revision"] == 1 and d["can_undo"] is True


def test_download_headers(user_client, db, doc_id):
    from app.models import Document

    db.get(Document, doc_id).filename = 'до"говор\r\nX: y.pdf'
    db.commit()
    r = user_client.get(f"/documents/{doc_id}/download")
    cd = r.headers["content-disposition"]
    assert r.headers["content-type"] == "application/pdf"
    assert cd.startswith("attachment;") and 'filename="edited.pdf"' in cd
    assert "filename*=UTF-8''" in cd and cd.endswith("-edited.pdf")
    assert "\r" not in cd and "\n" not in cd and '"X' not in cd


def test_undo_then_new_edit_drops_redo(user_client, doc_id):
    a = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    assert edit(user_client, doc_id, a, "от 05.03.2026").status_code == 200
    b = span_by_text(user_client, doc_id, 0, "Договор № 15")
    assert edit(user_client, doc_id, b, "Договор № 77").status_code == 200
    u = undo(user_client, doc_id)
    assert u.status_code == 200
    assert u.json() == {"revision": 3, "can_undo": True, "can_redo": True}
    c_span = span_by_text(user_client, doc_id, 0, "Договор № 15")
    r = edit(user_client, doc_id, c_span, "Договор № 99")
    assert r.status_code == 200
    d = user_client.get(f"/documents/{doc_id}").json()
    assert d["can_redo"] is False and d["can_undo"] is True
    rr = redo(user_client, doc_id)
    assert rr.status_code == 409 and rr.json()["detail"]["code"] == "nothing_to_redo"
    text = downloaded_text(user_client, doc_id)
    assert "от 05.03.2026" in text and "Договор № 99" in text and "Договор № 77" not in text
    layout_text = "\n".join(s["text"] for s in spans(user_client, doc_id))
    for s in spans(user_client, doc_id):
        assert s["text"] in text
    assert "Договор № 99" in layout_text


def test_undo_redo_cycle_and_empty(user_client, doc_id):
    nu = undo(user_client, doc_id)
    assert nu.status_code == 409 and nu.json()["detail"]["code"] == "nothing_to_undo"
    a = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    edit(user_client, doc_id, a, "от 05.03.2026")
    assert undo(user_client, doc_id).json()["can_redo"] is True
    assert "от 05.03.2026" not in downloaded_text(user_client, doc_id)
    r = redo(user_client, doc_id)
    assert r.json() == {"revision": 3, "can_undo": True, "can_redo": False}
    assert "от 05.03.2026" in downloaded_text(user_client, doc_id)


def test_no_room_returns_422_and_keeps_revision(user_client, doc_id):
    span = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    r = edit(user_client, doc_id, span, "очень длинный текст " * 40)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_room"
    d = user_client.get(f"/documents/{doc_id}").json()
    assert d["revision"] == 0 and d["can_undo"] is False


def test_edit_on_scan_page_422(user_client):
    scan_id = _upload(user_client, ocr_scan_pdf())
    fake = {
        "id": "0-0-0", "bbox": [10, 10, 100, 30], "origin": [10, 25], "text": "x",
        "font": "Helvetica", "size": 12, "color": 0, "flags": 0, "readable": True,
        "horizontal": True,
    }
    r = edit(user_client, scan_id, fake, "y")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "not_text_page"


def test_edit_validation(user_client, doc_id):
    span = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    assert edit(user_client, doc_id, span, "x" * 1001).status_code == 422
    assert edit(user_client, doc_id, span, "x", page=5).status_code in (404, 422)
    assert edit(user_client, doc_id, span, "x", page=-1).status_code in (404, 422)
    assert edit(user_client, doc_id, {**span, "bbox": [1, 2, 3]}, "x").status_code == 422
    assert edit(user_client, doc_id, {**span, "origin": "ab"}, "x").status_code == 422
    assert edit(user_client, doc_id, {**span, "size": "big"}, "x").status_code == 422
    assert user_client.get(f"/documents/{doc_id}").json()["revision"] == 0


@pytest.mark.parametrize("method,path", [
    ("get", "/documents/{id}"), ("delete", "/documents/{id}"),
    ("get", "/documents/{id}/pages/0/layout"), ("get", "/documents/{id}/pages/0/image"),
    ("post", "/documents/{id}/edits"), ("post", "/documents/{id}/undo"),
    ("post", "/documents/{id}/redo"), ("get", "/documents/{id}/download"),
])
def test_foreign_document_404(other_user_client, doc_id, method, path):
    kw = {"json": {"revision": 0}} if method == "post" else {}
    if method == "post" and path.endswith("/edits"):
        kw["json"] = {
            "page": 0, "new_text": "x", "revision": 0,
            "span": {"id": "0-0-0", "bbox": [0, 0, 1, 1], "origin": [0, 1], "text": "x",
                     "font": "F", "size": 1, "color": 0, "flags": 0, "readable": True,
                     "horizontal": True},
        }
    assert getattr(other_user_client, method)(path.format(id=doc_id), **kw).status_code == 404


def _ops_count(db, doc_id):
    from sqlalchemy import func, select

    from app.models import Operation

    return db.scalar(select(func.count()).select_from(Operation).where(Operation.document_id == doc_id))


def test_stale_revision_conflict_409_no_op_inserted(user_client, doc_id, db, monkeypatch):
    from app.api import documents as mod
    from app.models import Document

    span = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    real = mod.task_apply

    def apply_then_concurrent_bump(*a):
        res = real(*a)
        # параллельный запрос успел сменить ревизию между чтением и записью
        from sqlalchemy import update

        db.execute(update(Document).where(Document.id == doc_id).values(revision=Document.revision + 1))
        db.commit()
        return res

    monkeypatch.setattr(mod, "task_apply", apply_then_concurrent_bump)
    r = edit(user_client, doc_id, span, "от 05.03.2026")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "conflict"
    assert _ops_count(db, doc_id) == 0
    assert user_client.get(f"/documents/{doc_id}").json()["revision"] == 1  # только чужая правка


def test_undo_conflict_409(user_client, doc_id, db, monkeypatch):
    from app.api import documents as mod
    from app.models import Document

    a = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    edit(user_client, doc_id, a, "от 05.03.2026")
    real = mod._bump_revision

    def bump_after_concurrent(db_, doc_id_, expected):
        from sqlalchemy import update

        db_.execute(update(Document).where(Document.id == doc_id_).values(revision=Document.revision + 1))
        real(db_, doc_id_, expected)

    monkeypatch.setattr(mod, "_bump_revision", bump_after_concurrent)
    r = undo(user_client, doc_id)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "conflict"
    monkeypatch.undo()
    assert user_client.get(f"/documents/{doc_id}").json()["can_undo"] is True


def test_unexpected_worker_failure_500_keeps_state(app, db, user_client, doc_id, monkeypatch):
    from fastapi.testclient import TestClient

    from app.api import documents as mod

    span = span_by_text(user_client, doc_id, 0, "от 01.03.2026")

    def boom(*a):
        raise RuntimeError("boom")

    monkeypatch.setattr(mod, "task_apply", boom)
    with TestClient(app, raise_server_exceptions=False) as c:
        c.cookies.update(user_client.cookies)
        r = edit(c, doc_id, span, "от 05.03.2026")
    assert r.status_code == 500
    assert user_client.get(f"/documents/{doc_id}").json()["revision"] == 0
    assert _ops_count(db, doc_id) == 0


def test_page_out_of_range_is_404(user_client, doc_id):
    span = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    assert edit(user_client, doc_id, span, "x", page=5).status_code == 404
    assert edit(user_client, doc_id, span, "x", page=-1).status_code == 404


def test_download_text_equals_layout_text(user_client, doc_id):
    a = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    edit(user_client, doc_id, a, "от 05.03.2026")
    got = sorted(l for l in downloaded_text(user_client, doc_id).splitlines() if l.strip())
    want = sorted(s["text"] for s in spans(user_client, doc_id) if s["text"].strip())
    assert got == want


def test_edit_with_stale_revision_409_no_op(user_client, doc_id, db):
    a = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    assert edit(user_client, doc_id, a, "от 05.03.2026").status_code == 200
    # вкладка, видевшая ревизию 0, правит по старой раскладке
    b = span_by_text(user_client, doc_id, 0, "Договор № 15")
    r = edit(user_client, doc_id, b, "Договор № 77", revision=0)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "conflict"
    assert _ops_count(db, doc_id) == 1 and rev(user_client, doc_id) == 1


def test_undo_redo_with_stale_revision_409(user_client, doc_id):
    a = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    edit(user_client, doc_id, a, "от 05.03.2026")
    r = undo(user_client, doc_id, revision=0)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "conflict"
    assert user_client.get(f"/documents/{doc_id}").json()["can_redo"] is False
    assert undo(user_client, doc_id).status_code == 200
    r = redo(user_client, doc_id, revision=1)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "conflict"
    assert rev(user_client, doc_id) == 2


def test_edit_and_undo_require_revision(user_client, doc_id):
    span = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    r = user_client.post(f"/documents/{doc_id}/edits", json={"page": 0, "span": span, "new_text": "x"})
    assert r.status_code == 422
    assert user_client.post(f"/documents/{doc_id}/undo").status_code == 422


@pytest.mark.parametrize("bad", ["a\x00b", "line\nbreak", "tab\there", "\x1f"])
def test_new_text_control_chars_422(user_client, doc_id, bad):
    span = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    assert edit(user_client, doc_id, span, bad).status_code == 422
    assert rev(user_client, doc_id) == 0


def test_unsupported_chars_422(user_client, doc_id):
    span = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    r = edit(user_client, doc_id, span, "от 😀")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "unsupported_chars"


def test_original_gone_after_concurrent_delete_is_404(user_client, doc_id, storage, settings):
    storage.delete(f"docs/{doc_id}/original.pdf")
    (settings.work_dir / f"{doc_id}.pdf").unlink(missing_ok=True)
    assert user_client.get(f"/documents/{doc_id}/pages/0/layout").status_code == 404
    assert user_client.get(f"/documents/{doc_id}/download").status_code == 404


def test_work_copy_evicted_under_worker_is_refetched(user_client, doc_id, monkeypatch):
    from app.api import documents as mod

    real = mod.task_layout
    calls = []

    def evicted_once(*a):
        calls.append(1)
        if len(calls) == 1:
            raise FileNotFoundError("evicted")
        return real(*a)

    monkeypatch.setattr(mod, "task_layout", evicted_once)
    assert user_client.get(f"/documents/{doc_id}/pages/0/layout").status_code == 200
    assert len(calls) == 2
