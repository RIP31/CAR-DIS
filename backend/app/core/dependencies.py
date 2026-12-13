"""Authentication / authorization dependencies.

Two transports are accepted for the access token:

1. ``Authorization: Bearer <jwt>`` – for API clients and backwards compatibility.
2. The ``HttpOnly`` session cookie set by ``POST /api/auth/login`` – used by the
   browser frontend so the token is never readable by JavaScript.

Cookie-authenticated requests that change state must also send the
``X-CSRF-Token`` header matching the ``cardis_csrf`` cookie (double-submit
CSRF protection). Bearer-authenticated requests are not vulnerable to CSRF
because browsers never attach that header automatically.

All authorization decisions use the role stored in the database, never the
role claim inside the token.
"""

from __future__ import annotations

import secrets

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import verify_access_token
from app.models.user import User, UserRole
from app.repositories.user_repository import UserRepository

SESSION_COOKIE = "cardis_session"
CSRF_COOKIE = "cardis_csrf"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _verify_csrf(request: Request) -> None:
    if request.method in SAFE_METHODS:
        return
    cookie_token = request.cookies.get(CSRF_COOKIE)
    header_token = request.headers.get(CSRF_HEADER)
    if not cookie_token or not header_token or not secrets.compare_digest(cookie_token, header_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token missing or invalid",
        )


def get_current_user(
    request: Request,
    bearer_token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    token = bearer_token
    if not token:
        token = request.cookies.get(SESSION_COOKIE)
        if not token:
            raise _unauthorized()
        _verify_csrf(request)

    payload = verify_access_token(token)
    if not payload.sub:
        raise _unauthorized("Invalid or expired token")

    user = UserRepository(db).get_user_by_id(payload.sub)
    if not user:
        raise _unauthorized("User not found")
    if payload.ver != (user.token_version or 0):
        # Role or password changed since the token was issued.
        raise _unauthorized("Session has been revoked; please sign in again")
    return user


def get_optional_user(
    request: Request,
    bearer_token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    if not bearer_token and not request.cookies.get(SESSION_COOKIE):
        return None
    try:
        return get_current_user(request, bearer_token, db)
    except HTTPException:
        return None


def get_current_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not enough permissions",
        )
    return current_user
