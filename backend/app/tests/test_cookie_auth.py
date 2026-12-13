"""Browser sessions: HttpOnly cookie + double-submit CSRF token."""

from fastapi.testclient import TestClient

from app.models.user import UserRole
from app.tests.helpers import DEFAULT_PASSWORD, create_user


def _cookie_login(client: TestClient, db_session, email="cookie@example.com", role=UserRole.USER):
    create_user(db_session, email=email, role=role)
    response = client.post("/api/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
    assert response.status_code == 200
    return response


def test_login_sets_httponly_session_and_csrf_cookies(client, db_session) -> None:
    response = _cookie_login(client, db_session)
    set_cookie = response.headers.get_list("set-cookie")
    session = next(c for c in set_cookie if c.startswith("cardis_session="))
    csrf = next(c for c in set_cookie if c.startswith("cardis_csrf="))
    assert "HttpOnly" in session and "Path=/api" in session and "samesite=lax" in session.lower()
    assert "HttpOnly" not in csrf
    assert response.headers["Cache-Control"] == "no-store"


def test_cookie_session_authenticates_safe_requests(client, db_session) -> None:
    _cookie_login(client, db_session)
    assert client.get("/api/auth/me").status_code == 200


def test_state_change_without_csrf_header_is_rejected(client, db_session) -> None:
    _cookie_login(client, db_session)
    response = client.post("/api/notifications/read-all")
    assert response.status_code == 403
    assert "CSRF" in response.json()["detail"]


def test_state_change_with_wrong_csrf_header_is_rejected(client, db_session) -> None:
    _cookie_login(client, db_session)
    response = client.post("/api/notifications/read-all", headers={"X-CSRF-Token": "forged"})
    assert response.status_code == 403


def test_state_change_with_matching_csrf_header_succeeds(client, db_session) -> None:
    _cookie_login(client, db_session)
    token = client.cookies.get("cardis_csrf")
    response = client.post("/api/notifications/read-all", headers={"X-CSRF-Token": token})
    assert response.status_code == 204


def test_bearer_requests_do_not_need_csrf(client, db_session) -> None:
    response = _cookie_login(client, db_session)
    token = response.json()["access_token"]
    client.cookies.clear()
    assert client.post("/api/notifications/read-all", headers={"Authorization": f"Bearer {token}"}).status_code == 204


def test_logout_clears_cookies(client, db_session) -> None:
    _cookie_login(client, db_session)
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_tampered_cookie_is_rejected(client, db_session) -> None:
    _cookie_login(client, db_session)
    client.cookies.set("cardis_session", "not-a-jwt", path="/api")
    assert client.get("/api/auth/me").status_code == 401


def test_expired_session_returns_401(client, db_session) -> None:
    from datetime import timedelta

    from app.core.security import create_access_token

    user = create_user(db_session, email="expired@example.com")
    token = create_access_token(user.id, user.role, expires_delta=timedelta(seconds=-1))
    client.cookies.set("cardis_session", token, path="/api")
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired token"


def test_cookie_session_respects_admin_checks(client, db_session) -> None:
    _cookie_login(client, db_session, email="cookie-user@example.com")
    assert client.get("/api/auth/admin-only").status_code == 403
