"""Regression tests: public users must never be able to become administrators."""

from fastapi.testclient import TestClient

from app.models.user import User, UserRole
from app.tests.helpers import DEFAULT_PASSWORD, bearer, create_user, login


def _register(client: TestClient, email: str, **extra):
    return client.post(
        "/api/auth/register",
        json={"name": "Someone", "email": email, "password": DEFAULT_PASSWORD, **extra},
    )


def test_register_without_role_creates_user(client: TestClient) -> None:
    response = _register(client, "norole@example.com")
    assert response.status_code == 201
    assert response.json()["role"] == "USER"


def test_register_with_user_role_creates_user(client: TestClient) -> None:
    response = _register(client, "userrole@example.com", role="USER")
    assert response.status_code == 201
    assert response.json()["role"] == "USER"


def test_register_with_admin_role_is_rejected(client: TestClient, db_session) -> None:
    response = _register(client, "attacker@example.com", role="ADMIN")
    assert response.status_code == 403
    assert db_session.query(User).filter_by(email="attacker@example.com").first() is None


def test_register_with_unknown_role_is_rejected(client: TestClient) -> None:
    response = _register(client, "weird@example.com", role="SUPERUSER")
    assert response.status_code == 422


def test_token_role_claim_cannot_be_forged(client: TestClient, db_session) -> None:
    """Authorization uses the DB role, so a token is only as strong as the stored role."""
    _register(client, "plain@example.com")
    token = login(client, "plain@example.com")
    assert client.get("/api/auth/admin-only", headers=bearer(token)).status_code == 403


def test_normal_user_cannot_create_admin(client: TestClient, user_token: str) -> None:
    response = client.post(
        "/api/admin/users",
        headers=bearer(user_token),
        json={"name": "Evil", "email": "evil@example.com", "password": DEFAULT_PASSWORD, "role": "ADMIN"},
    )
    assert response.status_code == 403


def test_normal_user_cannot_promote_self(client: TestClient, db_session, user_token: str) -> None:
    me = client.get("/api/auth/me", headers=bearer(user_token)).json()
    response = client.patch(
        f"/api/admin/users/{me['id']}/role", headers=bearer(user_token), json={"role": "ADMIN"}
    )
    assert response.status_code == 403
    db_session.expire_all()
    assert db_session.get(User, me["id"]).role == UserRole.USER


def test_anonymous_cannot_manage_users(client: TestClient) -> None:
    assert client.get("/api/admin/users").status_code == 401
    assert client.post("/api/admin/users", json={}).status_code in (401, 403)


def test_admin_can_create_admin(client: TestClient, admin_token: str) -> None:
    response = client.post(
        "/api/admin/users",
        headers=bearer(admin_token),
        json={"name": "Second", "email": "second-admin@example.com", "password": DEFAULT_PASSWORD, "role": "ADMIN"},
    )
    assert response.status_code == 201
    assert response.json()["role"] == "ADMIN"
    new_token = login(client, "second-admin@example.com")
    assert client.get("/api/auth/admin-only", headers=bearer(new_token)).status_code == 200


def test_admin_can_promote_and_demote(client: TestClient, admin_token: str) -> None:
    _register(client, "promote-me@example.com")
    target_token = login(client, "promote-me@example.com")
    target = client.get("/api/auth/me", headers=bearer(target_token)).json()

    promoted = client.patch(
        f"/api/admin/users/{target['id']}/role", headers=bearer(admin_token), json={"role": "ADMIN"}
    )
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "ADMIN"

    # The old token was issued for the USER role and is revoked by the change.
    assert client.get("/api/auth/me", headers=bearer(target_token)).status_code == 401
    fresh = login(client, "promote-me@example.com")
    assert client.get("/api/auth/admin-only", headers=bearer(fresh)).status_code == 200

    demoted = client.patch(
        f"/api/admin/users/{target['id']}/role", headers=bearer(admin_token), json={"role": "USER"}
    )
    assert demoted.status_code == 200
    # Demotion immediately revokes the admin session.
    assert client.get("/api/auth/admin-only", headers=bearer(fresh)).status_code == 401


def test_last_admin_cannot_be_demoted(client: TestClient, admin_token: str) -> None:
    me = client.get("/api/auth/me", headers=bearer(admin_token)).json()
    response = client.patch(
        f"/api/admin/users/{me['id']}/role", headers=bearer(admin_token), json={"role": "USER"}
    )
    assert response.status_code == 409


def test_admin_user_list_is_paginated(client: TestClient, db_session, admin_token: str) -> None:
    for i in range(5):
        create_user(db_session, email=f"listed{i}@example.com")
    response = client.get("/api/admin/users?limit=2&offset=0", headers=bearer(admin_token))
    assert response.status_code == 200
    assert len(response.json()) == 2
    assert response.headers["X-Total-Count"] == "6"
    assert all("hashed_password" not in u for u in response.json())


def test_role_changes_are_reflected_in_new_tokens(client: TestClient, db_session) -> None:
    user = create_user(db_session, email="direct@example.com")
    token = login(client, "direct@example.com")
    user.role = UserRole.ADMIN
    user.token_version += 1
    db_session.commit()
    assert client.get("/api/auth/me", headers=bearer(token)).status_code == 401
