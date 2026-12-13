import logging
from functools import lru_cache

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, verify_password
from app.core.settings import get_settings
from app.models.user import User, UserRole
from app.repositories.user_repository import UserRepository
from app.schemas.auth import AdminUserCreate, Token, UserCreate, UserLogin

logger = logging.getLogger(__name__)


@lru_cache
def _dummy_hash() -> str:
    """Used to keep login timing similar whether or not the account exists."""
    return hash_password("timing-equalisation-password-1")


class AuthService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repository = UserRepository(db)

    # ------------------------------------------------------------------ users
    def _create(self, *, name: str, email: str, password: str, role: UserRole, **extra) -> User:
        if self.repository.get_user_by_email(email):
            raise ValueError("Email already exists")
        try:
            return self.repository.create_user(
                name=name,
                email=email,
                hashed_password=hash_password(password),
                role=role,
                **extra,
            )
        except IntegrityError as exc:  # concurrent registration with the same email
            self.db.rollback()
            raise ValueError("Email already exists") from exc

    def register_user(self, payload: UserCreate, **extra) -> User:
        """Public self-registration. Always creates a regular USER account.

        The role is never taken from the request; callers must reject requests
        that ask for a privileged role before calling this method.
        """
        return self._create(
            name=payload.name,
            email=payload.email,
            password=payload.password,
            role=UserRole.USER,
            **extra,
        )

    def create_user_as_admin(self, payload: AdminUserCreate, **extra) -> User:
        """Create an account with an explicit role. Only for authorised admins / bootstrap."""
        return self._create(
            name=payload.name,
            email=payload.email,
            password=payload.password,
            role=payload.role,
            **extra,
        )

    def change_role(self, *, actor: User, user_id: str, role: UserRole) -> User:
        user = self.repository.get_user_by_id(user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        if user.role == role:
            return user
        if user.role == UserRole.ADMIN and role != UserRole.ADMIN and self.repository.count_admins() <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot remove the last administrator",
            )
        user.role = role
        # Revoke every token issued under the previous role.
        user.token_version = (user.token_version or 0) + 1
        self.db.commit()
        self.db.refresh(user)
        logger.info(
            "user_role_changed",
            extra={"actor_id": actor.id, "target_user_id": user.id, "new_role": role.value},
        )
        return user

    # ------------------------------------------------------------------ login
    def authenticate_user(self, email: str, password: str) -> User | None:
        user = self.repository.get_user_by_email(email)
        if not user:
            verify_password(password, _dummy_hash())
            return None
        if not verify_password(password, user.hashed_password):
            return None
        return user

    def issue_token(self, user: User) -> Token:
        settings = get_settings()
        token = create_access_token(
            subject=user.id,
            role=user.role,  # always the role currently stored in the database
            token_version=user.token_version or 0,
        )
        return Token(access_token=token, expires_in=settings.access_token_expire_minutes * 60)

    def login_user(self, payload: UserLogin) -> Token:
        user = self.authenticate_user(payload.email, payload.password)
        if not user:
            raise ValueError("Invalid email or password")
        return self.issue_token(user)
