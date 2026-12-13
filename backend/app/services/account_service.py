"""Password reset, password change and email verification."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.security import generate_opaque_token, hash_opaque_token, hash_password, verify_password
from app.core.settings import get_settings
from app.models.user import User
from app.models.user_token import TokenPurpose, UserToken
from app.repositories.user_repository import UserRepository
from app.services.email_service import get_email_sender, password_reset_email, verification_email

logger = logging.getLogger(__name__)

INVALID_LINK = "This link is invalid or has expired. Please request a new one."


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class AccountService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.users = UserRepository(db)

    # ------------------------------------------------------------ tokens
    def _issue(self, user: User, purpose: TokenPurpose, lifetime: timedelta) -> str:
        # Only the newest link of each kind is valid.
        self.db.execute(
            update(UserToken)
            .where(UserToken.user_id == user.id, UserToken.purpose == purpose, UserToken.used_at.is_(None))
            .values(used_at=_now())
        )
        token, token_hash = generate_opaque_token()
        self.db.add(UserToken(user_id=user.id, purpose=purpose, token_hash=token_hash, expires_at=_now() + lifetime))
        self.db.commit()
        return token

    def _consume(self, token: str, purpose: TokenPurpose) -> User:
        record = self.db.execute(
            select(UserToken).where(UserToken.token_hash == hash_opaque_token(token)).with_for_update()
        ).scalar_one_or_none()
        if (
            record is None
            or record.purpose != purpose
            or record.used_at is not None
            or _as_aware(record.expires_at) <= _now()
        ):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=INVALID_LINK)
        user = self.users.get_user_by_id(record.user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=INVALID_LINK)
        record.used_at = _now()
        return user

    def _link(self, path: str, token: str) -> str:
        return f"{get_settings().frontend_base_url}{path}?token={quote(token)}"

    # ------------------------------------------------------------ password reset
    def request_password_reset(self, email: str) -> None:
        """Always behaves the same whether or not the account exists."""
        user = self.users.get_user_by_email(email)
        if user is None:
            logger.info("password_reset_requested_unknown_account")
            return
        settings = get_settings()
        token = self._issue(user, TokenPurpose.PASSWORD_RESET, timedelta(minutes=settings.password_reset_token_minutes))
        try:
            get_email_sender().send(
                password_reset_email(user.email, self._link("/reset-password", token), settings.password_reset_token_minutes)
            )
        except Exception:  # noqa: BLE001 - never reveal delivery problems to the requester
            logger.exception("password_reset_email_failed", extra={"user_id": user.id})
            return
        logger.info("password_reset_requested", extra={"user_id": user.id})

    def reset_password(self, token: str, new_password: str) -> None:
        try:
            user = self._consume(token, TokenPurpose.PASSWORD_RESET)
            user.hashed_password = hash_password(new_password)
            user.token_version = (user.token_version or 0) + 1  # sign out every session
            user.email_verified = True  # the link proved control of the inbox
            self.db.execute(
                update(UserToken)
                .where(UserToken.user_id == user.id, UserToken.purpose == TokenPurpose.PASSWORD_RESET, UserToken.used_at.is_(None))
                .values(used_at=_now())
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        logger.info("password_reset_completed", extra={"user_id": user.id})

    def change_password(self, user: User, current_password: str, new_password: str) -> User:
        if not verify_password(current_password, user.hashed_password):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
        if verify_password(new_password, user.hashed_password):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="New password must be different")
        user.hashed_password = hash_password(new_password)
        user.token_version = (user.token_version or 0) + 1
        self.db.commit()
        self.db.refresh(user)
        logger.info("password_changed", extra={"user_id": user.id})
        return user

    # ------------------------------------------------------------ email verification
    def send_verification(self, user: User) -> bool:
        if user.email_verified:
            return False
        settings = get_settings()
        token = self._issue(
            user, TokenPurpose.EMAIL_VERIFICATION, timedelta(hours=settings.email_verification_token_hours)
        )
        try:
            get_email_sender().send(
                verification_email(user.email, self._link("/verify-email", token), settings.email_verification_token_hours)
            )
        except Exception:  # noqa: BLE001
            logger.exception("verification_email_failed", extra={"user_id": user.id})
            return False
        return True

    def verify_email(self, token: str) -> User:
        try:
            user = self._consume(token, TokenPurpose.EMAIL_VERIFICATION)
            user.email_verified = True
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        self.db.refresh(user)
        logger.info("email_verified", extra={"user_id": user.id})
        return user
