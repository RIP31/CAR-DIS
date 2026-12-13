"""Browser session cookies.

* ``cardis_session`` - the JWT. ``HttpOnly`` (unreadable by JavaScript, so an
  XSS bug cannot steal it), ``Secure`` in production, ``SameSite=Lax``, and
  scoped to ``/api``.
* ``cardis_csrf`` - a random token readable by the frontend, which echoes it
  in the ``X-CSRF-Token`` header on state-changing requests (double-submit).
"""

from __future__ import annotations

import secrets

from fastapi import Response

from app.core.dependencies import CSRF_COOKIE, SESSION_COOKIE
from app.core.settings import get_settings


def set_session_cookies(response: Response, token: str) -> None:
    settings = get_settings()
    max_age = settings.access_token_expire_minutes * 60
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        domain=settings.cookie_domain,
        path="/api",
    )
    response.set_cookie(
        CSRF_COOKIE,
        secrets.token_urlsafe(32),
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        domain=settings.cookie_domain,
        path="/",
    )


def clear_session_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        SESSION_COOKIE, path="/api", domain=settings.cookie_domain,
        secure=settings.cookie_secure, httponly=True, samesite=settings.cookie_samesite,
    )
    response.delete_cookie(
        CSRF_COOKIE, path="/", domain=settings.cookie_domain,
        secure=settings.cookie_secure, samesite=settings.cookie_samesite,
    )
