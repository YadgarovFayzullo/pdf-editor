from datetime import datetime, timedelta, timezone

import pytest

from app.config import Settings
from app.main import create_app
from app.models import Invite, User


def _token(admin_client, role="user"):
    return admin_client.post("/invites", json={"role": role}).json()["url"].rsplit("/", 1)[1]


def test_invite_accept_login_me(client, admin_client):
    url = admin_client.post("/invites", json={"role": "user"}).json()["url"]
    assert url.startswith("http://localhost:3000/invite/")
    token = url.rsplit("/", 1)[1]
    assert client.get(f"/invites/{token}").json() == {"valid": True}
    r = client.post(f"/invites/{token}/accept", json={"email": "A@x.uz", "password": "secret123"})
    assert r.status_code == 204
    me = client.get("/auth/me").json()
    assert me["email"] == "a@x.uz" and me["role"] == "user"
    assert me["org"] == {"name": "Test Org", "max_file_mb": 50, "max_pages": 500}
    assert client.get(f"/invites/{token}").json() == {"valid": False}


def test_session_cookie_flags(client, admin_client):
    token = _token(admin_client)
    r = client.post(f"/invites/{token}/accept", json={"email": "a@x.uz", "password": "secret123"})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "max-age=2592000" in cookie
    assert "secure" not in cookie  # cookie_secure=False в тестах


def test_invite_token_stored_hashed(db, admin_client):
    token = _token(admin_client)
    import hashlib

    assert db.query(Invite).filter_by(token_hash=token).first() is None
    assert db.query(Invite).order_by(Invite.id.desc()).first().token_hash == hashlib.sha256(token.encode()).hexdigest()


def test_invite_single_use(client, admin_client):
    token = _token(admin_client)
    body = {"email": "a@x.uz", "password": "secret123"}
    assert client.post(f"/invites/{token}/accept", json=body).status_code == 204
    body["email"] = "b@x.uz"
    assert client.post(f"/invites/{token}/accept", json=body).status_code == 410


def test_invite_expired(client, admin_client, db):
    token = _token(admin_client)
    inv = db.query(Invite).order_by(Invite.id.desc()).first()
    inv.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()
    assert client.get(f"/invites/{token}").json() == {"valid": False}
    r = client.post(f"/invites/{token}/accept", json={"email": "a@x.uz", "password": "secret123"})
    assert r.status_code == 410


def test_unknown_invite_410(client):
    r = client.post("/invites/nope/accept", json={"email": "a@x.uz", "password": "secret123"})
    assert r.status_code == 410


def test_invite_role_applied(client, admin_client, db):
    token = _token(admin_client, "admin")
    client.post(f"/invites/{token}/accept", json={"email": "a@x.uz", "password": "secret123"})
    assert db.query(User).filter_by(email="a@x.uz").one().role == "admin"


def test_duplicate_email_409(client, admin_client):
    token = _token(admin_client)
    r = client.post(f"/invites/{token}/accept", json={"email": "ADMIN@test.uz", "password": "secret123"})
    assert r.status_code == 409
    assert client.get(f"/invites/{token}").json() == {"valid": True}


def test_user_cannot_invite(user_client):
    assert user_client.post("/invites", json={"role": "user"}).status_code == 403


def test_invite_requires_session(client):
    assert client.post("/invites", json={"role": "user"}).status_code == 401


def test_login_wrong_password_401(client, admin_client):
    wrong = client.post("/auth/login", json={"email": "admin@test.uz", "password": "nope-nope"})
    missing = client.post("/auth/login", json={"email": "ghost@test.uz", "password": "secret123"})
    assert wrong.status_code == missing.status_code == 401
    assert wrong.json() == missing.json()


def test_login_logout(client, admin_client):
    assert client.post("/auth/login", json={"email": "Admin@test.uz", "password": "secret123"}).status_code == 204
    assert client.get("/auth/me").status_code == 200
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/auth/me").status_code == 401


def test_me_without_session_401(client):
    assert client.get("/auth/me").status_code == 401


def test_tampered_cookie_401(client):
    client.cookies.set("session", "1.garbage.sig")
    assert client.get("/auth/me").status_code == 401


def test_short_password_422(client, admin_client):
    token = _token(admin_client)
    r = client.post(f"/invites/{token}/accept", json={"email": "a@x.uz", "password": "short"})
    assert r.status_code == 422
    assert client.get(f"/invites/{token}").json() == {"valid": True}


def test_other_user_is_distinct(user_client, other_user_client):
    assert user_client.get("/auth/me").json()["id"] != other_user_client.get("/auth/me").json()["id"]


def test_refuses_default_secret_with_secure_cookie(tmp_path):
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(Settings(database_url="sqlite://", cookie_secure=True))
    create_app(Settings(database_url="sqlite://", cookie_secure=True, secret_key="x" * 32))


def test_workers_in_app_state(app, client):
    assert app.state.workers.n == 0


def test_cli_create_org_admin(db, settings, monkeypatch, capsys):
    from app import cli
    from app.models import Organization

    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(cli, "get_session_factory", lambda: (lambda: _Ctx(db)))
    cli.main(["create-org-admin", "--org", "Acme"])
    url = capsys.readouterr().out.strip()
    assert url.startswith("http://localhost:3000/invite/")
    assert db.query(Organization).filter_by(name="Acme").one()
    assert db.query(Invite).one().role == "admin"


class _Ctx:
    def __init__(self, s):
        self.s = s

    def __enter__(self):
        return self.s

    def __exit__(self, *a):
        return False


def test_accept_race_loses_claim(client, admin_client, db, monkeypatch):
    from sqlalchemy import update

    from app.api import invites

    token = _token(admin_client)
    real_find = invites._find

    def find_then_other_accept_wins(db_, tok):
        inv = real_find(db_, tok)
        db_.execute(update(Invite).where(Invite.id == inv.id).values(used_at=datetime.now(timezone.utc)))
        return inv

    monkeypatch.setattr(invites, "_find", find_then_other_accept_wins)
    r = client.post(f"/invites/{token}/accept", json={"email": "late@x.uz", "password": "secret123"})
    assert r.status_code == 410
    assert db.query(User).filter_by(email="late@x.uz").first() is None


def test_login_verifies_hash_for_unknown_user(client, monkeypatch):
    from app.api import auth as auth_api

    calls = []
    real = auth_api.verify_password
    monkeypatch.setattr(auth_api, "verify_password", lambda p, h: calls.append(h) or real(p, h))
    assert client.post("/auth/login", json={"email": "ghost@x.uz", "password": "whatever1"}).status_code == 401
    assert calls == [auth_api.DUMMY_HASH]


def test_login_field_limits_422(client):
    r = client.post("/auth/login", json={"email": "a@x.uz", "password": "p" * 257})
    assert r.status_code == 422


def test_invite_url_strips_trailing_slash(admin_client, app):
    app.state.settings.public_base_url = "http://h.example/"
    url = admin_client.post("/invites", json={"role": "user"}).json()["url"]
    assert url.startswith("http://h.example/invite/")
