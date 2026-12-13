from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.purchase import Purchase, PurchaseStatus


class PurchaseRepository:
    """Data access for reservations. Methods flush but never commit; the
    service layer owns the transaction boundary."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, purchase: Purchase) -> Purchase:
        self.db.add(purchase)
        self.db.flush()
        return purchase

    def get_purchase(self, purchase_id: str, *, for_update: bool = False) -> Purchase | None:
        statement = select(Purchase).where(Purchase.id == purchase_id)
        if for_update:
            statement = statement.with_for_update()
        return self.db.execute(statement).scalar_one_or_none()

    def _page(self, statement, count_statement, offset: int, limit: int) -> tuple[list[Purchase], int]:
        total = self.db.execute(count_statement).scalar_one()
        rows = self.db.execute(
            statement.order_by(Purchase.created_at.desc(), Purchase.id).offset(offset).limit(limit)
        ).scalars().all()
        return list(rows), total

    def get_purchases_by_user(self, user_id: str, *, offset: int = 0, limit: int = 100) -> tuple[list[Purchase], int]:
        condition = Purchase.user_id == user_id
        return self._page(
            select(Purchase).where(condition),
            select(func.count()).select_from(Purchase).where(condition),
            offset,
            limit,
        )

    def get_all_purchases(
        self,
        *,
        offset: int = 0,
        limit: int = 100,
        status: PurchaseStatus | None = None,
    ) -> tuple[list[Purchase], int]:
        statement = select(Purchase)
        count_statement = select(func.count()).select_from(Purchase)
        if status is not None:
            statement = statement.where(Purchase.status == status)
            count_statement = count_statement.where(Purchase.status == status)
        return self._page(statement, count_statement, offset, limit)
