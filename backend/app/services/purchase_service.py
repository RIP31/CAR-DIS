"""Reservation workflow.

Every public method is a single database transaction: stock changes,
reservation changes, timeline entries and notifications are committed
together or rolled back together.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.domain.reservation_states import (
    CUSTOMER_CANCELLABLE,
    InvalidTransitionError,
    stock_delta,
    validate_transition,
)
from app.models.notification import Notification
from app.models.purchase import Purchase, PurchaseStatus
from app.models.user import User
from app.repositories.purchase_repository import PurchaseRepository
from app.repositories.user_repository import UserRepository
from app.schemas.purchase import PurchaseCancel, PurchaseCreate, PurchaseStatusUpdate
from app.services.inventory_service import InventoryService, OutOfStockError

logger = logging.getLogger(__name__)

_NOTIFICATIONS: dict[PurchaseStatus, tuple[str, str]] = {
    PurchaseStatus.RESERVATION_SUBMITTED: ("Reservation Submitted", "Your reservation request for {vehicle} has been submitted successfully."),
    PurchaseStatus.DEALER_REVIEWING: ("Dealer Reviewing", "A dealer representative is currently reviewing your reservation for {vehicle}."),
    PurchaseStatus.CONFIRMED: ("Reservation Confirmed", "Dealer accepted your reservation for {vehicle}."),
    PurchaseStatus.DOCUMENTS_VERIFICATION: ("Documents Verification", "Your documents are currently undergoing verification."),
    PurchaseStatus.FINANCE_APPROVAL: ("Finance Approved", "Your vehicle finance application has been approved."),
    PurchaseStatus.PAYMENT_PENDING: ("Payment Pending", "Your reservation payment is pending. Please complete the transaction."),
    PurchaseStatus.PAYMENT_RECEIVED: ("Payment Received", "Payment has been received successfully for your {vehicle} reservation."),
    PurchaseStatus.READY_FOR_DELIVERY: ("Ready for Delivery", "Your vehicle {vehicle} is prepped and ready for delivery."),
    PurchaseStatus.DELIVERED: ("Vehicle Delivered", "Congratulations! Your {vehicle} has been delivered successfully."),
    PurchaseStatus.CANCELLED: ("Reservation Cancelled", "Your reservation request for {vehicle} was cancelled."),
    PurchaseStatus.REJECTED: ("Reservation Rejected", "Your reservation request for {vehicle} was rejected by the dealer."),
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _reference(prefix: str) -> str:
    return f"{prefix}-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:10].upper()}"


def can_customer_cancel(purchase: Purchase) -> bool:
    return purchase.status in CUSTOMER_CANCELLABLE


class PurchaseService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repository = PurchaseRepository(db)
        self.inventory = InventoryService(db)
        self.user_repository = UserRepository(db)

    # ----------------------------------------------------------- helpers
    def _notify(self, user_id: str, purchase_status: PurchaseStatus, vehicle_name: str, extra: str = "") -> None:
        title, template = _NOTIFICATIONS.get(
            purchase_status, ("Status Update", f"Your reservation status is now {purchase_status.value}.")
        )
        self.db.add(Notification(user_id=user_id, title=title, message=template.format(vehicle=vehicle_name) + extra))

    @staticmethod
    def _append_timeline(purchase: Purchase, new_status: PurchaseStatus, note: str, actor: str) -> None:
        timeline = list(purchase.timeline or [])
        timeline.append({"status": new_status.value, "timestamp": _now_iso(), "note": note, "actor": actor})
        purchase.timeline = timeline  # reassign so the JSON column is marked dirty

    def _commit(self) -> None:
        try:
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    # ----------------------------------------------------------- create
    def create_purchase(self, user_id: str, payload: PurchaseCreate) -> Purchase:
        try:
            user = self.user_repository.get_user_by_id(user_id)
            if not user:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

            # Lock the vehicle row for the rest of the transaction.
            vehicle = self.inventory.lock_vehicle(payload.vehicle_id)
            if not vehicle:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")

            # Atomic conditional decrement: fails with 409 if stock is insufficient.
            self.inventory.reserve(vehicle.id, payload.quantity)

            variant = "Standard"
            if vehicle.description:
                try:
                    desc_data = json.loads(vehicle.description)
                    if isinstance(desc_data, dict):
                        variant = str(desc_data.get("variant") or "Standard")[:100]
                except (ValueError, TypeError):
                    pass

            reservation_number = _reference("RES")
            purchase = Purchase(
                user_id=user_id,
                customer_name=payload.customer_name or user.name,
                customer_email=payload.customer_email or user.email,
                vehicle_id=vehicle.id,
                vehicle_name=f"{vehicle.make} {vehicle.model}",
                manufacturer=vehicle.make,
                model=vehicle.model,
                variant=variant,
                purchase_price=vehicle.price * payload.quantity,
                quantity=payload.quantity,
                invoice_number=_reference("INV"),
                reservation_number=reservation_number,
                phone=payload.phone,
                alternate_phone=payload.alternate_phone,
                address_line=payload.address_line,
                city=payload.city,
                state=payload.state,
                country=payload.country,
                postal_code=payload.postal_code,
                govt_id_type=payload.govt_id_type,
                govt_id_number=payload.govt_id_number,
                driving_license_number=payload.driving_license_number,
                date_of_birth=payload.date_of_birth.isoformat() if payload.date_of_birth else None,
                preferred_visit_date=payload.preferred_visit_date,
                preferred_visit_time=payload.preferred_visit_time,
                finance_required=bool(payload.finance_required),
                trade_in_required=bool(payload.trade_in_required),
                customer_notes=payload.customer_notes,
                status=PurchaseStatus.RESERVATION_SUBMITTED,
                reservation_status=PurchaseStatus.RESERVATION_SUBMITTED.value,
                timeline=[
                    {
                        "status": PurchaseStatus.RESERVATION_SUBMITTED.value,
                        "timestamp": _now_iso(),
                        "note": "Reservation request successfully submitted by the customer.",
                        "actor": "customer",
                    }
                ],
            )
            self.repository.add(purchase)
            self._notify(
                user_id,
                PurchaseStatus.RESERVATION_SUBMITTED,
                purchase.vehicle_name,
                extra=f" (Reservation: {reservation_number})",
            )
            self._commit()
        except Exception:
            self.db.rollback()
            raise
        self.db.refresh(purchase)
        logger.info("reservation_created", extra={"purchase_id": purchase.id, "vehicle_id": purchase.vehicle_id})
        return purchase

    # ----------------------------------------------------------- transitions
    def _transition(
        self,
        purchase_id: str,
        target: PurchaseStatus,
        *,
        actor: str,
        note: str | None,
        expected_delivery_date=None,
        dealer_notes: str | None = None,
        owner_id: str | None = None,
        allowed_from: frozenset[PurchaseStatus] | None = None,
    ) -> Purchase:
        try:
            purchase = self.repository.get_purchase(purchase_id, for_update=True)
            if not purchase or (owner_id is not None and purchase.user_id != owner_id):
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found")

            current = purchase.status
            if allowed_from is not None and current != target and current not in allowed_from:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Reservations in status '{current.value}' can no longer be cancelled online. Please contact the dealer.",
                )
            try:
                validate_transition(current, target)
            except InvalidTransitionError as exc:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

            if dealer_notes is not None:
                purchase.dealer_notes = dealer_notes
            if expected_delivery_date is not None:
                purchase.expected_delivery_date = expected_delivery_date

            if current == target:
                # Idempotent: repeating a status never touches stock or notifies twice.
                self._commit()
                self.db.refresh(purchase)
                return purchase

            delta = stock_delta(current, target, purchase.quantity)
            if delta < 0 and not purchase.vehicle_id:
                raise OutOfStockError("The vehicle for this reservation no longer exists")
            if delta < 0:
                self.inventory.lock_vehicle(purchase.vehicle_id)
            self.inventory.apply_delta(purchase.vehicle_id, delta)

            purchase.status = target
            purchase.reservation_status = target.value
            self._append_timeline(purchase, target, note or f"Reservation status updated to {target.value}.", actor)
            self._notify(purchase.user_id, target, purchase.vehicle_name)
            self._commit()
        except Exception:
            self.db.rollback()
            raise
        self.db.refresh(purchase)
        logger.info(
            "reservation_status_changed",
            extra={"purchase_id": purchase.id, "from": current.value, "to": target.value, "stock_delta": delta, "actor": actor},
        )
        return purchase

    def update_status(self, purchase_id: str, payload: PurchaseStatusUpdate) -> Purchase:
        return self._transition(
            purchase_id,
            payload.status,
            actor="dealer",
            note=payload.dealer_notes,
            dealer_notes=payload.dealer_notes,
            expected_delivery_date=payload.expected_delivery_date,
        )

    def cancel_by_customer(self, user: User, purchase_id: str, payload: PurchaseCancel) -> Purchase:
        # The status check happens again under the row lock inside _transition.
        note = "Cancelled by the customer." + (f" Reason: {payload.reason}" if payload.reason else "")
        return self._transition(
            purchase_id,
            PurchaseStatus.CANCELLED,
            actor="customer",
            note=note,
            owner_id=user.id,
            allowed_from=CUSTOMER_CANCELLABLE,
        )

    # ----------------------------------------------------------- queries
    def get_user_purchases(self, user_id: str, *, offset: int = 0, limit: int = 100) -> tuple[list[Purchase], int]:
        return self.repository.get_purchases_by_user(user_id, offset=offset, limit=limit)

    def get_all_purchases(self, *, offset: int = 0, limit: int = 100, status: PurchaseStatus | None = None) -> tuple[list[Purchase], int]:
        return self.repository.get_all_purchases(offset=offset, limit=limit, status=status)

    def get_purchase(self, purchase_id: str) -> Purchase | None:
        return self.repository.get_purchase(purchase_id)
