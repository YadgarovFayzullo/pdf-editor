import pytest
from sqlalchemy import select

from app import cli
from app.models import User


def test_password_refused_outside_test_env(monkeypatch):
    monkeypatch.delenv("ENV", raising=False)
    with pytest.raises(SystemExit):
        cli.main(["create-org-admin", "--org", "X", "--email", "a@b.c", "--password", "secret123"])


def test_password_creates_admin_in_test_env(monkeypatch, db):
    monkeypatch.setenv("ENV", "test")
    monkeypatch.setattr(cli, "get_session_factory", lambda: (lambda: db))
    cli.main(["create-org-admin", "--org", "X", "--email", "A@B.c", "--password", "secret123"])
    user = db.scalar(select(User).where(User.email == "a@b.c"))
    assert user is not None and user.role == "admin"
