import threading
from datetime import datetime, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, TimestampSigner
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_db
from app.models import User

SESSION_COOKIE = "session"
SESSION_MAX_AGE = 30 * 24 * 3600

_hasher = PasswordHasher()
# Каждый хеш argon2 — ~64 МБ памяти и заметное CPU: одновременно не больше 4,
# остальные ждут (страховка поверх ограничения частоты входа).
ARGON2_CONCURRENCY = 4
_argon2_slots = threading.BoundedSemaphore(ARGON2_CONCURRENCY)


def hash_password(p: str) -> str:
    with _argon2_slots:
        return _hasher.hash(p)


def verify_password(p: str, h: str) -> bool:
    with _argon2_slots:
        try:
            return _hasher.verify(h, p)
        except (VerificationError, InvalidHashError):
            return False


DUMMY_HASH = hash_password("dummy-password-for-timing")


def as_utc(dt: datetime) -> datetime:
    """SQLite отдаёт naive datetime; считаем их UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def set_session_cookie(response: Response, user_id: int, settings: Settings) -> None:
    value = TimestampSigner(settings.secret_key).sign(str(user_id)).decode()
    response.set_cookie(
        SESSION_COOKIE,
        value,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )


def current_user(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> User:
    raw = request.cookies.get(SESSION_COOKIE)
    if not raw:
        raise HTTPException(401, "not authenticated")
    try:
        user_id = int(
            TimestampSigner(settings.secret_key).unsign(raw, max_age=SESSION_MAX_AGE)
        )
    except (BadSignature, ValueError):
        raise HTTPException(401, "not authenticated")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(401, "not authenticated")
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "admin only")
    return user
