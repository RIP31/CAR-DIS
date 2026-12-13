from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.user import User, UserRole


class UserRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create_user(
        self,
        *,
        name: str,
        email: str,
        hashed_password: str,
        role: UserRole,
        commit: bool = True,
        **extra,
    ) -> User:
        user = User(
            name=name,
            email=email.strip().lower(),
            hashed_password=hashed_password,
            role=role,
            **extra,
        )
        self.db.add(user)
        if commit:
            self.db.commit()
            self.db.refresh(user)
        else:
            self.db.flush()
        return user

    def get_user_by_email(self, email: str) -> User | None:
        statement = select(User).where(func.lower(User.email) == email.strip().lower())
        return self.db.execute(statement).scalars().first()

    def get_user_by_id(self, user_id: str) -> User | None:
        statement = select(User).where(User.id == user_id)
        return self.db.execute(statement).scalar_one_or_none()

    def list_users(self, *, offset: int = 0, limit: int = 50, search: str | None = None) -> tuple[list[User], int]:
        statement = select(User)
        count_statement = select(func.count()).select_from(User)
        if search:
            pattern = f"%{search.strip().lower()}%"
            condition = func.lower(User.email).like(pattern) | func.lower(User.name).like(pattern)
            statement = statement.where(condition)
            count_statement = count_statement.where(condition)
        statement = statement.order_by(User.created_at.desc(), User.id).offset(offset).limit(limit)
        total = self.db.execute(count_statement).scalar_one()
        return list(self.db.execute(statement).scalars().all()), total

    def count_admins(self) -> int:
        statement = select(func.count()).select_from(User).where(User.role == UserRole.ADMIN)
        return self.db.execute(statement).scalar_one()
