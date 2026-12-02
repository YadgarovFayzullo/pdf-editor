import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.db import Base
from app import models  # noqa: F401  (register tables)
from app.storage import LocalStorage


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(engine)()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def storage(tmp_path):
    return LocalStorage(tmp_path / "storage")


@pytest.fixture
def settings(tmp_path):
    return Settings(
        database_url="sqlite://",
        secret_key="test",
        local_storage_dir=tmp_path / "storage",
        work_dir=tmp_path / "work",
        pdf_workers=0,
        cookie_secure=False,
    )


@pytest.fixture
def reg():
    from pathlib import Path

    from app.pdf.fonts import FontRegistry

    return FontRegistry(Path(__file__).resolve().parents[1] / "fonts")


@pytest.fixture
def app(db, storage, settings):
    from app.db import get_db
    from app.main import create_app, get_storage

    application = create_app(settings)
    application.dependency_overrides[get_db] = lambda: db
    application.dependency_overrides[get_storage] = lambda: storage
    return application


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient

    with TestClient(app) as c:  # with — запускает lifespan (app.state.workers)
        yield c


@pytest.fixture
def org(db):
    from app.models import Organization

    o = Organization(name="Test Org")
    db.add(o)
    db.commit()
    return o


@pytest.fixture
def login_as(app, db, org):
    """login_as(role, email=None) -> новый залогиненный TestClient (свой cookie jar).
    Пользователь создаётся в общей организации `org`; тот же email — тот же пользователь."""
    from fastapi.testclient import TestClient

    from app.auth import hash_password
    from app.models import User

    clients = []

    def _login(role: str = "user", email: str | None = None) -> TestClient:
        email = email or f"{role}@test.uz"
        if not db.query(User).filter_by(email=email).first():
            db.add(
                User(org_id=org.id, email=email, password_hash=hash_password("secret123"), role=role)
            )
            db.commit()
        c = TestClient(app)
        c.__enter__()
        clients.append(c)
        r = c.post("/auth/login", json={"email": email, "password": "secret123"})
        assert r.status_code == 204
        return c

    yield _login
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture
def admin_client(login_as):
    return login_as("admin")


@pytest.fixture
def user_client(login_as):
    return login_as("user")


@pytest.fixture
def other_user_client(login_as):
    """Другой пользователь той же организации."""
    return login_as("user", "other@test.uz")
