"""Shared test helpers (import after conftest has configured the environment)."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.user import User, UserRole
from app.schemas.auth import AdminUserCreate
from app.services.auth_service import AuthService

DEFAULT_PASSWORD = "Password123!"


def create_user(
    db: Session,
    *,
    email: str,
    role: UserRole = UserRole.USER,
    password: str = DEFAULT_PASSWORD,
    name: str | None = None,
    email_verified: bool = True,
) -> User:
    """Create a user directly (bypasses public registration, which cannot create admins)."""
    return AuthService(db).create_user_as_admin(
        AdminUserCreate(name=name or email.split("@")[0].title(), email=email, password=password, role=role),
        email_verified=email_verified,
    )


def login(client: TestClient, email: str, password: str = DEFAULT_PASSWORD) -> str:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    # Bearer-token helper: drop the browser session cookies so tests that use
    # several identities (or none) are not silently authenticated by a cookie.
    client.cookies.clear()
    return response.json()["access_token"]


def register_and_login(client: TestClient, db: Session, *, email: str, role: str = "USER") -> str:
    """Return a bearer token for a new user with the requested role."""
    if role == "ADMIN":
        create_user(db, email=email, role=UserRole.ADMIN)
    else:
        response = client.post(
            "/api/auth/register",
            json={"name": email.split("@")[0].title(), "email": email, "password": DEFAULT_PASSWORD},
        )
        assert response.status_code == 201, response.text
    return login(client, email)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
