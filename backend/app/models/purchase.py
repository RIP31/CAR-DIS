import uuid
from datetime import date, datetime, time, timezone
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Time,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.crypto import EncryptedString
from app.core.database import Base


class PurchaseStatus(str, Enum):
    RESERVATION_SUBMITTED = "Reservation Submitted"
    DEALER_REVIEWING = "Dealer Reviewing"
    CONFIRMED = "Confirmed"
    DOCUMENTS_VERIFICATION = "Documents Verification"
    FINANCE_APPROVAL = "Finance Approval"
    PAYMENT_PENDING = "Payment Pending"
    PAYMENT_RECEIVED = "Payment Received"
    READY_FOR_DELIVERY = "Ready for Delivery"
    DELIVERED = "Delivered"
    CANCELLED = "Cancelled"
    REJECTED = "Rejected"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# JSONB on PostgreSQL, JSON (text) elsewhere.
TimelineType = JSON().with_variant(JSONB(), "postgresql")


class Purchase(Base):
    __tablename__ = "purchases"
    __table_args__ = (
        CheckConstraint("quantity >= 1", name="ck_purchases_quantity_positive"),
        CheckConstraint("purchase_price >= 0", name="ck_purchases_price_non_negative"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    customer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    customer_email: Mapped[str] = mapped_column(String(255), nullable=False)
    vehicle_id: Mapped[str | None] = mapped_column(
        ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    vehicle_name: Mapped[str] = mapped_column(String(255), nullable=False)
    manufacturer: Mapped[str] = mapped_column(String(100), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    variant: Mapped[str] = mapped_column(String(100), nullable=False)
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(14, 2, asdecimal=True), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    invoice_number: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    status: Mapped[PurchaseStatus] = mapped_column(
        SAEnum(PurchaseStatus, name="purchase_status", native_enum=False),
        nullable=False,
        default=PurchaseStatus.RESERVATION_SUBMITTED,
        index=True,
    )
    purchase_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    # Reservation Workflow Fields
    reservation_number: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    alternate_phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    address_line: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    govt_id_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Encrypted at rest (AES-256-GCM); never returned unmasked in list responses.
    govt_id_number: Mapped[str | None] = mapped_column(EncryptedString(512), nullable=True)
    driving_license_number: Mapped[str | None] = mapped_column(EncryptedString(512), nullable=True)
    date_of_birth: Mapped[str | None] = mapped_column(EncryptedString(512), nullable=True)
    preferred_visit_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    preferred_visit_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    finance_required: Mapped[bool | None] = mapped_column(nullable=True, default=False)
    trade_in_required: Mapped[bool | None] = mapped_column(nullable=True, default=False)
    customer_notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    dealer_notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    expected_delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # List of {"status", "timestamp", "note", "actor"} entries, oldest first.
    timeline: Mapped[list[dict[str, Any]] | None] = mapped_column(TimelineType, nullable=True)
    reservation_status: Mapped[str | None] = mapped_column(String(100), nullable=True, default="Reservation Submitted")
