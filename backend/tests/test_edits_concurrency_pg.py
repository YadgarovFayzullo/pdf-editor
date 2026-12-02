"""Конкурентные правки на настоящем Postgres. Запуск:
TEST_PG_URL=postgresql+psycopg://postgres:postgres@localhost:5433/postgres pytest tests/test_edits_concurrency_pg.py"""
import asyncio
import os

import httpx
import pytest

from tests.fixtures.pdfs import contract_pdf

PG_URL = os.environ.get("TEST_PG_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_PG_URL не задан")


def test_two_concurrent_edits_no_hang_and_consistent_revision(tmp_path):
    from sqlalchemy import create_engine, func, select
    from sqlalchemy.orm import sessionmaker

    from app.auth import hash_password
    from app.config import Settings
    from app.db import Base, get_db
    from app.main import create_app, get_storage
    from app.models import Document, Operation, Organization, User
    from app.storage import LocalStorage

    engine = create_engine(PG_URL)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine)  # как в проде: сессия на запрос
    with factory() as s:
        org = Organization(name="o")
        s.add(org)
        s.flush()
        s.add(User(org_id=org.id, email="u@test.uz", password_hash=hash_password("secret123"), role="user"))
        s.commit()

    settings = Settings(
        database_url=PG_URL, secret_key="test", local_storage_dir=tmp_path / "st",
        work_dir=tmp_path / "w", pdf_workers=0, cookie_secure=False,
    )
    app = create_app(settings)

    def _db():
        s = factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_storage] = lambda: LocalStorage(tmp_path / "st")

    async def scenario():
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
                r = await c.post("/auth/login", json={"email": "u@test.uz", "password": "secret123"})
                assert r.status_code == 204
                r = await c.post("/documents", files={"file": ("c.pdf", contract_pdf(), "application/pdf")})
                doc_id = r.json()["id"]
                lay = (await c.get(f"/documents/{doc_id}/pages/0/layout")).json()["spans"]
                span = next(x for x in lay if x["text"] == "от 01.03.2026")

                async def one(text):
                    return await c.post(
                        f"/documents/{doc_id}/edits", json={"page": 0, "span": span, "new_text": text, "revision": 0}
                    )

                rs = await asyncio.wait_for(
                    asyncio.gather(one("от 05.03.2026"), one("от 06.03.2026"), one("от 07.03.2026")), 10
                )
                return doc_id, [x.status_code for x in rs]

    doc_id, codes = asyncio.run(scenario())
    assert set(codes) <= {200, 409} and 200 in codes
    with factory() as s:
        rev = s.scalar(select(Document.revision).where(Document.id == doc_id))
        n_ops = s.scalar(select(func.count()).select_from(Operation).where(Operation.document_id == doc_id))
    assert rev == n_ops == codes.count(200)
    Base.metadata.drop_all(engine)
    engine.dispose()
