from app.models import Document, Operation
from tests.fixtures.pdfs import contract_pdf, encrypted_pdf, ocr_scan_pdf


def _upload(c, data=None, name="c.pdf", **form):
    return c.post(
        "/documents",
        files={"file": (name, data if data is not None else contract_pdf(), "application/pdf")},
        data=form,
    )


def test_upload_and_get(user_client):
    r = _upload(user_client)
    assert r.status_code == 201
    body = r.json()
    assert body["page_kinds"] == ["text"] and body["revision"] == 0
    g = user_client.get(f"/documents/{body['id']}")
    assert g.status_code == 200
    assert g.json()["can_undo"] is False and g.json()["can_redo"] is False
    lst = user_client.get("/documents").json()
    assert [d["id"] for d in lst] == [body["id"]]


def test_upload_scan_marked(user_client):
    assert _upload(user_client, ocr_scan_pdf()).json()["page_kinds"] == ["scan"]


def test_upload_too_large(user_client, org, db):
    org.max_file_mb = 0
    db.commit()
    r = _upload(user_client)
    assert r.status_code == 413 and r.json()["detail"]["code"] == "too_large"


def test_upload_broken(user_client):
    r = _upload(user_client, b"not a pdf")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "broken"


def test_upload_encrypted_flow(user_client):
    data = encrypted_pdf("1234")
    r = _upload(user_client, data)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "needs_password"
    r = _upload(user_client, data, password="bad")
    assert r.json()["detail"]["code"] == "wrong_password"
    assert _upload(user_client, data, password="1234").status_code == 201


def test_layout_and_image(user_client):
    doc_id = _upload(user_client).json()["id"]
    lay = user_client.get(f"/documents/{doc_id}/pages/0/layout")
    assert lay.status_code == 200
    assert "Договор № 15" in " ".join(s["text"] for s in lay.json()["spans"])
    img = user_client.get(f"/documents/{doc_id}/pages/0/image?scale=1&v=0")
    assert img.status_code == 200
    assert img.headers["content-type"] == "image/webp"
    assert img.content[:4] == b"RIFF"
    assert img.headers["cache-control"] == "private, max-age=86400"
    stale = user_client.get(f"/documents/{doc_id}/pages/0/image?scale=1&v=5")
    assert stale.headers["cache-control"] == "no-store"


def test_page_out_of_range_404(user_client):
    doc_id = _upload(user_client).json()["id"]
    assert user_client.get(f"/documents/{doc_id}/pages/1/layout").status_code == 404
    assert user_client.get(f"/documents/{doc_id}/pages/-1/layout").status_code == 404
    assert user_client.get(f"/documents/{doc_id}/pages/1/image").status_code == 404


def test_foreign_document_404(user_client, other_user_client):
    doc_id = _upload(user_client).json()["id"]
    assert other_user_client.get(f"/documents/{doc_id}").status_code == 404
    assert other_user_client.delete(f"/documents/{doc_id}").status_code == 404
    assert other_user_client.get("/documents").json() == []


def test_delete_removes_storage(user_client, storage, db, settings):
    doc_id = _upload(user_client).json()["id"]
    user_client.get(f"/documents/{doc_id}/pages/0/layout")  # создаёт локальную копию
    local = settings.work_dir / f"{doc_id}.pdf"
    assert local.exists()
    db.add(Operation(document_id=doc_id, seq=1, payload={"x": 1}))
    db.commit()
    assert user_client.delete(f"/documents/{doc_id}").status_code == 204
    assert db.get(Document, doc_id) is None
    assert db.query(Operation).count() == 0
    assert not local.exists()
    import pytest

    with pytest.raises(FileNotFoundError):
        storage.get(f"docs/{doc_id}/original.pdf")
    assert user_client.get(f"/documents/{doc_id}").status_code == 404


def test_upload_rejects_oversized_content_length_early(user_client, org, db):
    org.max_file_mb = 1
    db.commit()
    r = user_client.post(
        "/documents",
        content=b"x",
        headers={"content-type": "multipart/form-data; boundary=b", "content-length": str(2 * 1024 * 1024)},
    )
    assert r.status_code == 413 and r.json()["detail"]["code"] == "too_large"


def test_web_process_does_not_import_pymupdf():
    import subprocess
    import sys

    code = "import app.main, sys; assert 'pymupdf' not in sys.modules, 'pymupdf imported'"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_chunked_upload_aborted_without_full_read(user_client, app, org, db):
    """Прямой ASGI-вызов: TestClient сам вычитывает тело до приложения, а тут видно,
    сколько кусков приложение реально запросило."""
    import asyncio

    org.max_file_mb = 1
    db.commit()
    cookie = "; ".join(f"{k}={v}" for k, v in user_client.cookies.items())
    pulled = []
    sent = {}

    async def run():
        chunks = [
            b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.pdf"\r\n'
            b"Content-Type: application/pdf\r\n\r\n"
        ] + [b"x" * (1024 * 1024)] * 200  # 200 МБ, если дочитать до конца

        async def receive():
            if len(pulled) < len(chunks):
                pulled.append(1)
                return {"type": "http.request", "body": chunks[len(pulled) - 1], "more_body": True}
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.start":
                sent["status"] = message["status"]

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "path": "/documents",
            "raw_path": b"/documents",
            "query_string": b"",
            "root_path": "",
            "scheme": "http",
            "server": ("test", 80),
            "headers": [
                (b"content-type", b"multipart/form-data; boundary=b"),
                (b"cookie", cookie.encode()),
            ],
            "app": app,
        }
        await app(scope, receive, send)

    asyncio.run(run())
    assert sent["status"] == 413
    assert len(pulled) < 10


def test_upload_openapi_declares_multipart(app):
    schema = app.openapi()["paths"]["/documents"]["post"]["requestBody"]
    assert "multipart/form-data" in schema["content"]
