"""Centralised, concurrency-safe inventory adjustments.

Every change to ``vehicles.quantity`` that results from a reservation goes
through this module. Methods never commit: they run inside the caller's
transaction so the stock change and the reservation change succeed or fail
together.

Overselling is prevented twice over:

1. ``SELECT ... FOR UPDATE`` locks the vehicle row (PostgreSQL) so concurrent
   reservations for the same vehicle are serialised.
2. The decrement is a single conditional ``UPDATE ... WHERE quantity >= n``;
   if it matches no row the stock was insufficient. This is atomic on every
   database, and a ``CHECK (quantity >= 0)`` constraint backs it up.
"""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.vehicle import Vehicle


class OutOfStockError(HTTPException):
    def __init__(self, detail: str = "Vehicle out of stock") -> None:
        super().__init__(status_code=status.HTTP_409_CONFLICT, detail=detail)


class InventoryService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def lock_vehicle(self, vehicle_id: str) -> Vehicle | None:
        statement = select(Vehicle).where(Vehicle.id == vehicle_id).with_for_update()
        return self.db.execute(statement).scalar_one_or_none()

    def reserve(self, vehicle_id: str, quantity: int) -> None:
        if quantity < 1:
            raise ValueError("quantity must be positive")
        result = self.db.execute(
            update(Vehicle)
            .where(Vehicle.id == vehicle_id, Vehicle.quantity >= quantity)
            .values(quantity=Vehicle.quantity - quantity)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise OutOfStockError()

    def release(self, vehicle_id: str, quantity: int) -> None:
        if quantity < 1:
            raise ValueError("quantity must be positive")
        self.db.execute(
            update(Vehicle)
            .where(Vehicle.id == vehicle_id)
            .values(quantity=Vehicle.quantity + quantity)
            .execution_options(synchronize_session=False)
        )

    def restock(self, vehicle_id: str, quantity: int) -> None:
        self.release(vehicle_id, quantity)

    def apply_delta(self, vehicle_id: str | None, delta: int) -> None:
        if not vehicle_id or delta == 0:
            return
        if delta > 0:
            self.release(vehicle_id, delta)
        else:
            self.reserve(vehicle_id, -delta)
