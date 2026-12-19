from __future__ import annotations

from fastapi import Cookie, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import get_db
from app.modules.stays.schemas import GuestMeOut
from app.modules.stays.service import resolve_active_guest_session

GUEST_SESSION_COOKIE_NAME = "stayos_guest_session"

_guest_bearer = HTTPBearer(auto_error=False)


def get_guest_session_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_guest_bearer),
    cookie_token: str | None = Cookie(default=None, alias=GUEST_SESSION_COOKIE_NAME),
) -> str:
    raw_token: str | None = None
    if credentials is not None and credentials.scheme.lower() == "bearer":
        raw_token = credentials.credentials
    elif cookie_token:
        raw_token = cookie_token

    if not raw_token:
        raise AppError(401, "unauthenticated", "Guest session authentication required")
    return raw_token


def get_current_guest(
    raw_token: str = Depends(get_guest_session_token),
    db: Session = Depends(get_db),
) -> GuestMeOut:
    return resolve_active_guest_session(db, raw_token)
