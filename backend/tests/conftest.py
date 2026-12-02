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
