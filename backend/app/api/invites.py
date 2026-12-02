import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import as_utc, get_app_settings, hash_password, require_admin, set_session_cookie
from app.config import Settings
from app.db import get_db
from app.models import Invite, User
from app.ratelimit import limit_invites

router = APIRouter(prefix="/invites", tags=["invites"])

INVITE_TTL = timedelta(days=7)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_invite(
    db: Session, org_id: int, role: str, created_by: int | None, settings: Settings
) -> str:
    """Создаёт приглашение, возвращает ссылку."""
    token = secrets.token_urlsafe(32)
    db.add(
        Invite(
            org_id=org_id,
            token_hash=hash_token(token),
            role=role,
            created_by=created_by,
            expires_at=datetime.now(timezone.utc) + INVITE_TTL,
        )
    )
    db.commit()
    return f"{settings.public_base_url.rstrip('/')}/invite/{token}"


def _find(db: Session, token: str) -> Invite | None:
    return db.scalar(select(Invite).where(Invite.token_hash == hash_token(token)))


def _usable(invite: Invite | None) -> bool:
    return (
        invite is not None
        and invite.used_at is None
        and as_utc(invite.expires_at) > datetime.now(timezone.utc)
    )


class InviteIn(BaseModel):
    role: Literal["admin", "user"]


class AcceptIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=256)


@router.post("")
def invite(
    body: InviteIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return {"url": create_invite(db, admin.org_id, body.role, admin.id, settings)}


@router.get("/{token}", dependencies=[Depends(limit_invites)])
def check(token: str, db: Session = Depends(get_db)) -> dict:
    return {"valid": _usable(_find(db, token))}


@router.post("/{token}/accept", status_code=204, dependencies=[Depends(limit_invites)])
def accept(
    token: str,
    body: AcceptIn,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> Response:
    inv = _find(db, token)
    if not _usable(inv):
        raise HTTPException(410, "invite is invalid, expired or already used")
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(422, "invalid email")
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(409, "email already registered")
    now = datetime.now(timezone.utc)
    # Атомарный захват: из двух параллельных accept выиграет ровно один.
    claimed = db.execute(
        update(Invite)
        .where(Invite.id == inv.id, Invite.used_at.is_(None), Invite.expires_at > now)
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(410, "invite is invalid, expired or already used")
    user = User(
        org_id=inv.org_id, email=email, password_hash=hash_password(body.password), role=inv.role
    )
    db.add(user)
    try:
        db.commit()  # захват и создание пользователя — одна транзакция
    except IntegrityError:
        db.rollback()  # откат возвращает приглашение в неиспользованное
        raise HTTPException(409, "email already registered")
    response = Response(status_code=204)
    set_session_cookie(response, user.id, settings)
    return response
