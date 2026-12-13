"""Concurrent reservations must never oversell.

Runs against whatever DATABASE_URL the suite uses. On PostgreSQL (CI) this
exercises SELECT ... FOR UPDATE; on SQLite it exercises the atomic
conditional UPDATE and the database write lock.
"""

import threading

import pytest
from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.models.purchase import Purchase
from app.models.user import UserRole
from app.models.vehicle import Vehicle
from app.schemas.purchase import PurchaseCreate
from app.services.purchase_service import PurchaseService
from app.tests.helpers import create_user


def _race(vehicle_id: str, user_ids: list[str]) -> list[object]:
    barrier = threading.Barrier(len(user_ids))
    results: list[object] = [None] * len(user_ids)

    def attempt(index: int, user_id: str) -> None:
        session = SessionLocal()
        try:
            barrier.wait()
            PurchaseService(session).create_purchase(user_id, PurchaseCreate(vehicle_id=vehicle_id, quantity=1))
            results[index] = "ok"
        except Exception as exc:  # noqa: BLE001 - we record every outcome
            results[index] = exc
        finally:
            session.close()

    threads = [threading.Thread(target=attempt, args=(i, uid)) for i, uid in enumerate(user_ids)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return results


def _setup(db_session, stock: int, customers: int):
    vehicle = Vehicle(make="Ferrari", model="Roma", category="Sports", price=250000, quantity=stock)
    db_session.add(vehicle)
    db_session.commit()
    users = [create_user(db_session, email=f"racer{i}@example.com", role=UserRole.USER).id for i in range(customers)]
    return vehicle.id, users


def _counts(db_session, vehicle_id):
    db_session.expire_all()
    stock = db_session.get(Vehicle, vehicle_id).quantity
    reservations = db_session.execute(
        select(func.count()).select_from(Purchase).where(Purchase.vehicle_id == vehicle_id)
    ).scalar_one()
    return stock, reservations


def test_two_customers_race_for_last_unit(db_session) -> None:
    vehicle_id, users = _setup(db_session, stock=1, customers=2)
    results = _race(vehicle_id, users)
    assert results.count("ok") == 1, results
    stock, reservations = _counts(db_session, vehicle_id)
    assert stock == 0
    assert reservations == 1


@pytest.mark.parametrize("stock,customers", [(1, 8), (3, 8)])
def test_many_customers_never_oversell(db_session, stock, customers) -> None:
    vehicle_id, users = _setup(db_session, stock=stock, customers=customers)
    results = _race(vehicle_id, users)
    successes = results.count("ok")
    final_stock, reservations = _counts(db_session, vehicle_id)
    assert 1 <= successes <= stock
    assert reservations == successes
    assert final_stock == stock - successes
    assert final_stock >= 0
