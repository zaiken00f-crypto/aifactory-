"""Request dependencies: database session and single-user authentication."""

from __future__ import annotations

import hmac
from collections.abc import Iterator
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, status
from itsdangerous import BadSignature, TimestampSigner
from sqlalchemy.orm import Session

from clipforge_platform.db import session_scope
from clipforge_platform.settings import Settings, get_settings

COOKIE = "cf_session"


def db() -> Iterator[Session]:
    with session_scope() as session:
        yield session


Db = Annotated[Session, Depends(db)]
Cfg = Annotated[Settings, Depends(get_settings)]


def _signer(settings: Settings) -> TimestampSigner:
    return TimestampSigner(settings.session_secret, salt="clipforge-session")


def issue_session(settings: Settings) -> str:
    return _signer(settings).sign(b"owner").decode()


def password_matches(settings: Settings, candidate: str) -> bool:
    return bool(settings.admin_password) and hmac.compare_digest(
        settings.admin_password.encode(), candidate.encode()
    )


def is_authenticated(settings: Settings, token: str | None) -> bool:
    if not settings.admin_password:
        return True  # auth disabled: local development only
    if not token:
        return False
    try:
        _signer(settings).unsign(token, max_age=settings.session_days * 86400)
    except BadSignature:
        return False
    return True


def require_user(settings: Cfg, cf_session: Annotated[str | None, Cookie()] = None) -> None:
    if not is_authenticated(settings, cf_session):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "authentication required")


Auth = Depends(require_user)
