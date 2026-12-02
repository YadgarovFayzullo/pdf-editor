from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import (
    SESSION_COOKIE,
    current_user,
    get_app_settings,
    set_session_cookie,
    DUMMY_HASH,
    verify_password,
)
from app.config import Settings
from app.db import get_db
from app.models import Organization, User
from app.ratelimit import client_ip, enforce, get_auth_limits

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=256)


@router.post("/login", status_code=204)
def login(
    body: LoginIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> Response:
    email = body.email.strip().lower()
    limits = get_auth_limits(request)
    enforce(limits.login_ip, client_ip(request))
    enforce(limits.login_email, email)
    user = db.scalar(select(User).where(User.email == email))
    # Хеш проверяем всегда (для несуществующего — фиктивный), чтобы время ответа не выдавало наличие email.
    password_ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if user is None or not password_ok:
        raise HTTPException(401, "invalid credentials")
    limits.login_email.reset(email)  # счётчик почты — против подбора, верный пароль его снимает
    response = Response(status_code=204)
    set_session_cookie(response, user.id, settings)
    return response


@router.post("/logout", status_code=204)
def logout() -> Response:
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE)
    return response


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    org = db.get(Organization, user.org_id)
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "org": {"name": org.name, "max_file_mb": org.max_file_mb, "max_pages": org.max_pages},
    }
