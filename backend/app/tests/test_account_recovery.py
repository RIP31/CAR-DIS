"""Password reset, password change and email verification."""

import re
from datetime import datetime, timedelta, timezone

import pytest

from app.core.security import hash_opaque_token
from app.models.user import User
from app.models.user_token import TokenPurpose, UserToken
from app.services.email_service import OutboxEmailSender, set_email_sender
from app.tests.helpers import DEFAULT_PASSWORD, bearer, create_user, login

NEW_PASSWORD = "BrandNew456!"


@pytest.fixture
def outbox():
    sender = OutboxEmailSender()
    set_email_sender(sender)
    yield sender
    set_email_sender(None)


def _token_from(message) -> str:
    match = re.search(r"token=([A-Za-z0-9_\-%]+)", message.text)
    assert match, "link missing from email"
    return match.group(1)


def test_forgot_password_sends_single_use_link(client, db_session, outbox) -> None:
    create_user(db_session, email="reset@example.com")
    response = client.post("/api/auth/password/forgot", json={"email": "Reset@Example.com"})
    assert response.status_code == 202
    assert len(outbox.messages) == 1
    message = outbox.messages[0]
    assert message.to == "reset@example.com"
    assert "/reset-password?token=" in message.text
    # The raw token is never stored, only its hash.
    token = _token_from(message)
    stored = db_session.query(UserToken).one()
    assert stored.token_hash == hash_opaque_token(token)
    assert token not in stored.token_hash


def test_forgot_password_does_not_reveal_unknown_accounts(client, outbox) -> None:
    known = client.post("/api/auth/password/forgot", json={"email": "nobody@example.com"})
    assert known.status_code == 202
    assert known.json()["detail"].startswith("If an account exists")
    assert outbox.messages == []


def test_reset_password_changes_password_and_revokes_sessions(client, db_session, outbox) -> None:
    create_user(db_session, email="reset2@example.com")
    old_token = login(client, "reset2@example.com")
    client.post("/api/auth/password/forgot", json={"email": "reset2@example.com"})
    token = _token_from(outbox.messages[-1])

    response = client.post("/api/auth/password/reset", json={"token": token, "new_password": NEW_PASSWORD})
    assert response.status_code == 200

    assert client.get("/api/auth/me", headers=bearer(old_token)).status_code == 401
    assert client.post("/api/auth/login", json={"email": "reset2@example.com", "password": DEFAULT_PASSWORD}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "reset2@example.com", "password": NEW_PASSWORD}).status_code == 200

    # Single use.
    again = client.post("/api/auth/password/reset", json={"token": token, "new_password": "Another789!"})
    assert again.status_code == 400


def test_only_newest_reset_link_is_valid(client, db_session, outbox) -> None:
    create_user(db_session, email="reset3@example.com")
    client.post("/api/auth/password/forgot", json={"email": "reset3@example.com"})
    first = _token_from(outbox.messages[-1])
    client.post("/api/auth/password/forgot", json={"email": "reset3@example.com"})
    second = _token_from(outbox.messages[-1])
    assert client.post("/api/auth/password/reset", json={"token": first, "new_password": NEW_PASSWORD}).status_code == 400
    assert client.post("/api/auth/password/reset", json={"token": second, "new_password": NEW_PASSWORD}).status_code == 200


def test_expired_reset_link_is_rejected(client, db_session, outbox) -> None:
    create_user(db_session, email="reset4@example.com")
    client.post("/api/auth/password/forgot", json={"email": "reset4@example.com"})
    token = _token_from(outbox.messages[-1])
    record = db_session.query(UserToken).one()
    record.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()
    assert client.post("/api/auth/password/reset", json={"token": token, "new_password": NEW_PASSWORD}).status_code == 400


def test_reset_rejects_bogus_token_and_weak_password(client, outbox) -> None:
    assert client.post("/api/auth/password/reset", json={"token": "x" * 40, "new_password": NEW_PASSWORD}).status_code == 400
    assert client.post("/api/auth/password/reset", json={"token": "x" * 40, "new_password": "short"}).status_code == 422


def test_verification_token_cannot_reset_password(client, db_session, outbox) -> None:
    client.post("/api/auth/register", json={"name": "V", "email": "mix@example.com", "password": DEFAULT_PASSWORD})
    token = _token_from(outbox.messages[-1])
    assert client.post("/api/auth/password/reset", json={"token": token, "new_password": NEW_PASSWORD}).status_code == 400


def test_registration_sends_verification_and_link_verifies(client, db_session, outbox) -> None:
    response = client.post("/api/auth/register", json={"name": "V", "email": "verify@example.com", "password": DEFAULT_PASSWORD})
    assert response.status_code == 201
    assert response.json()["email_verified"] is False
    assert "/verify-email?token=" in outbox.messages[-1].text

    token = _token_from(outbox.messages[-1])
    verified = client.post("/api/auth/verify-email", json={"token": token})
    assert verified.status_code == 200
    assert verified.json()["email_verified"] is True
    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 400


def test_resend_verification_requires_login(client, db_session, outbox) -> None:
    assert client.post("/api/auth/verify-email/resend").status_code == 401
    create_user(db_session, email="unverified@example.com", email_verified=False)
    token = login(client, "unverified@example.com")
    assert client.post("/api/auth/verify-email/resend", headers=bearer(token)).status_code == 202
    assert len(outbox.messages) == 1


def test_resend_verification_skips_verified_users(client, db_session, outbox) -> None:
    create_user(db_session, email="done@example.com", email_verified=True)
    token = login(client, "done@example.com")
    assert client.post("/api/auth/verify-email/resend", headers=bearer(token)).status_code == 202
    assert outbox.messages == []


def test_unverified_users_cannot_reserve_when_required(client, db_session, monkeypatch) -> None:
    from app.core import settings as settings_module

    monkeypatch.setattr(settings_module.get_settings(), "require_email_verification", True)
    create_user(db_session, email="unv@example.com", email_verified=False)
    token = login(client, "unv@example.com")
    response = client.post("/api/purchases", headers=bearer(token), json={"vehicle_id": "x", "quantity": 1})
    assert response.status_code in (403, 422)


def test_change_password(client, db_session) -> None:
    create_user(db_session, email="change@example.com")
    token = login(client, "change@example.com")

    wrong = client.post(
        "/api/auth/password/change",
        headers=bearer(token),
        json={"current_password": "nope-1234", "new_password": NEW_PASSWORD},
    )
    assert wrong.status_code == 400

    ok = client.post(
        "/api/auth/password/change",
        headers=bearer(token),
        json={"current_password": DEFAULT_PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert ok.status_code == 200
    # Old bearer tokens are revoked.
    assert client.get("/api/auth/me", headers=bearer(token)).status_code == 401
    assert client.post("/api/auth/login", json={"email": "change@example.com", "password": NEW_PASSWORD}).status_code == 200


def test_reset_email_failure_is_not_revealed(client, db_session) -> None:
    class Failing:
        def send(self, message):
            raise RuntimeError("provider down")

    set_email_sender(Failing())
    try:
        create_user(db_session, email="fail@example.com")
        assert client.post("/api/auth/password/forgot", json={"email": "fail@example.com"}).status_code == 202
    finally:
        set_email_sender(None)


def test_email_links_use_configured_frontend(db_session, outbox, monkeypatch) -> None:
    from app.core import settings as settings_module
    from app.services.account_service import AccountService

    monkeypatch.setattr(settings_module.get_settings(), "frontend_base_url", "https://cardis.example.com")
    user = create_user(db_session, email="link@example.com")
    AccountService(db_session).request_password_reset(user.email)
    assert "https://cardis.example.com/reset-password?token=" in outbox.messages[-1].text
    assert db_session.get(User, user.id) is not None
    assert db_session.query(UserToken).filter_by(purpose=TokenPurpose.PASSWORD_RESET).count() == 1
