"""Stock must always equal initial stock minus units held by active reservations."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.domain.reservation_states import (
    ACTIVE_STATES,
    InvalidTransitionError,
    holds_stock,
    stock_delta,
    validate_transition,
)
from app.models.purchase import Purchase, PurchaseStatus as S
from app.models.vehicle import Vehicle
from app.tests.helpers import bearer, register_and_login


# ----------------------------------------------------------------- pure rules
def test_stock_holding_states() -> None:
    assert not holds_stock(S.CANCELLED)
    assert not holds_stock(S.REJECTED)
    assert holds_stock(S.DELIVERED)
    assert all(holds_stock(s) for s in ACTIVE_STATES)


@pytest.mark.parametrize(
    "current,target,delta",
    [
        (S.RESERVATION_SUBMITTED, S.CONFIRMED, 0),
        (S.CONFIRMED, S.CANCELLED, 2),
        (S.RESERVATION_SUBMITTED, S.REJECTED, 2),
        (S.REJECTED, S.CONFIRMED, -2),
        (S.CANCELLED, S.RESERVATION_SUBMITTED, -2),
        (S.CANCELLED, S.CANCELLED, 0),
        (S.READY_FOR_DELIVERY, S.DELIVERED, 0),
    ],
)
def test_stock_delta(current, target, delta) -> None:
    assert stock_delta(current, target, 2) == delta


@pytest.mark.parametrize(
    "current,target",
    [
        (S.DELIVERED, S.CANCELLED),
        (S.DELIVERED, S.RESERVATION_SUBMITTED),
        (S.CANCELLED, S.DELIVERED),
        (S.CANCELLED, S.PAYMENT_RECEIVED),
        (S.CANCELLED, S.REJECTED),
        (S.REJECTED, S.CANCELLED),
    ],
)
def test_invalid_transitions(current, target) -> None:
    with pytest.raises(InvalidTransitionError):
        validate_transition(current, target)


# ----------------------------------------------------------------- API level
@pytest.fixture
def setup(client: TestClient, db_session):
    admin = register_and_login(client, db_session, email="inv-admin@example.com", role="ADMIN")
    user = register_and_login(client, db_session, email="inv-user@example.com", role="USER")
    vehicle = client.post(
        "/api/vehicles",
        headers=bearer(admin),
        json={"make": "Kia", "model": "EV6", "category": "Electric", "price": 52000.10, "quantity": 3},
    ).json()
    return admin, user, vehicle


def _reserve(client, user, vehicle_id, quantity=1):
    return client.post("/api/purchases", headers=bearer(user), json={"vehicle_id": vehicle_id, "quantity": quantity})


def _set_status(client, admin, purchase_id, status):
    return client.patch(f"/api/admin/purchases/{purchase_id}/status", headers=bearer(admin), json={"status": status})


def _stock(client, vehicle_id) -> int:
    return client.get(f"/api/vehicles/{vehicle_id}").json()["quantity"]


def _assert_consistent(db_session, vehicle_id: str, initial: int) -> None:
    db_session.expire_all()
    held = db_session.execute(
        select(func.coalesce(func.sum(Purchase.quantity), 0)).where(
            Purchase.vehicle_id == vehicle_id, Purchase.status.notin_([S.CANCELLED, S.REJECTED])
        )
    ).scalar_one()
    stock = db_session.get(Vehicle, vehicle_id).quantity
    assert stock >= 0
    assert stock + held == initial


def test_full_lifecycle_keeps_stock_consistent(client, db_session, setup) -> None:
    admin, user, vehicle = setup
    purchase = _reserve(client, user, vehicle["id"], 2).json()
    assert _stock(client, vehicle["id"]) == 1
    assert purchase["purchase_price"] == pytest.approx(104000.20)

    for status in ["Dealer Reviewing", "Confirmed", "Documents Verification", "Finance Approval",
                   "Payment Pending", "Payment Received", "Ready for Delivery", "Delivered"]:
        response = _set_status(client, admin, purchase["id"], status)
        assert response.status_code == 200, response.text
        _assert_consistent(db_session, vehicle["id"], 3)
    assert _stock(client, vehicle["id"]) == 1

    final = client.get(f"/api/purchases/{purchase['id']}", headers=bearer(user)).json()
    assert [entry["status"] for entry in final["timeline"]] == [
        "Reservation Submitted", "Dealer Reviewing", "Confirmed", "Documents Verification", "Finance Approval",
        "Payment Pending", "Payment Received", "Ready for Delivery", "Delivered",
    ]
    # Delivered is terminal.
    assert _set_status(client, admin, purchase["id"], "Cancelled").status_code == 409


def test_confirmed_to_cancelled_releases_stock(client, db_session, setup) -> None:
    admin, user, vehicle = setup
    purchase = _reserve(client, user, vehicle["id"]).json()
    _set_status(client, admin, purchase["id"], "Confirmed")
    assert _set_status(client, admin, purchase["id"], "Cancelled").status_code == 200
    assert _stock(client, vehicle["id"]) == 3
    _assert_consistent(db_session, vehicle["id"], 3)


def test_pending_to_rejected_releases_stock(client, db_session, setup) -> None:
    admin, user, vehicle = setup
    purchase = _reserve(client, user, vehicle["id"]).json()
    assert _set_status(client, admin, purchase["id"], "Rejected").status_code == 200
    assert _stock(client, vehicle["id"]) == 3


def test_duplicate_cancellation_does_not_double_restore(client, db_session, setup) -> None:
    admin, user, vehicle = setup
    purchase = _reserve(client, user, vehicle["id"]).json()
    for _ in range(3):
        assert _set_status(client, admin, purchase["id"], "Cancelled").status_code == 200
    assert _stock(client, vehicle["id"]) == 3
    _assert_consistent(db_session, vehicle["id"], 3)
    timeline = client.get(f"/api/purchases/{purchase['id']}", headers=bearer(user)).json()["timeline"]
    assert [e["status"] for e in timeline].count("Cancelled") == 1


def test_rejected_to_confirmed_reserves_stock_again(client, db_session, setup) -> None:
    admin, user, vehicle = setup
    purchase = _reserve(client, user, vehicle["id"]).json()
    _set_status(client, admin, purchase["id"], "Rejected")
    assert _stock(client, vehicle["id"]) == 3
    assert _set_status(client, admin, purchase["id"], "Confirmed").status_code == 200
    assert _stock(client, vehicle["id"]) == 2  # the old stock-drift bug left this at 3
    _assert_consistent(db_session, vehicle["id"], 3)


def test_cancelled_reopen_fails_when_stock_gone(client, db_session, setup) -> None:
    admin, user, vehicle = setup
    purchase = _reserve(client, user, vehicle["id"]).json()
    _set_status(client, admin, purchase["id"], "Cancelled")
    # Someone else takes all remaining units.
    other = register_and_login(client, db_session, email="inv-other@example.com", role="USER")
    assert _reserve(client, other, vehicle["id"], 3).status_code == 201
    assert _stock(client, vehicle["id"]) == 0

    reopen = _set_status(client, admin, purchase["id"], "Reservation Submitted")
    assert reopen.status_code == 409
    assert _stock(client, vehicle["id"]) == 0
    assert client.get(f"/api/purchases/{purchase['id']}", headers=bearer(user)).json()["status"] == "Cancelled"
    _assert_consistent(db_session, vehicle["id"], 3)


def test_invalid_transition_returns_409_and_changes_nothing(client, db_session, setup) -> None:
    admin, user, vehicle = setup
    purchase = _reserve(client, user, vehicle["id"]).json()
    _set_status(client, admin, purchase["id"], "Cancelled")
    response = _set_status(client, admin, purchase["id"], "Delivered")
    assert response.status_code == 409
    assert _stock(client, vehicle["id"]) == 3


def test_unknown_status_is_422(client, setup) -> None:
    admin, user, vehicle = setup
    purchase = _reserve(client, user, vehicle["id"]).json()
    assert _set_status(client, admin, purchase["id"], "Teleported").status_code == 422


def test_cannot_reserve_more_than_stock(client, db_session, setup) -> None:
    admin, user, vehicle = setup
    assert _reserve(client, user, vehicle["id"], 4).status_code == 409
    assert _stock(client, vehicle["id"]) == 3


def test_failed_reservation_rolls_back_everything(client, db_session, setup) -> None:
    admin, user, vehicle = setup
    assert _reserve(client, user, vehicle["id"], 99).status_code in (409, 422)
    db_session.expire_all()
    assert db_session.query(Purchase).count() == 0
    assert _stock(client, vehicle["id"]) == 3


def test_timeline_grows_beyond_old_4000_char_limit(client, db_session, setup) -> None:
    admin, user, vehicle = setup
    purchase = _reserve(client, user, vehicle["id"]).json()
    long_note = "x" * 900
    for i in range(12):
        status = "Dealer Reviewing" if i % 2 == 0 else "Confirmed"
        response = client.patch(
            f"/api/admin/purchases/{purchase['id']}/status",
            headers=bearer(admin),
            json={"status": status, "dealer_notes": long_note},
        )
        assert response.status_code == 200, response.text
    timeline = client.get(f"/api/purchases/{purchase['id']}", headers=bearer(user)).json()["timeline"]
    assert len(timeline) == 13
    assert sum(len(e["note"] or "") for e in timeline) > 4000


def test_restock_is_atomic(client, setup) -> None:
    admin, _, vehicle = setup
    response = client.post(f"/api/vehicles/{vehicle['id']}/restock?quantity=2", headers=bearer(admin))
    assert response.status_code == 200
    assert response.json()["quantity"] == 5


def test_money_is_exact(client, setup) -> None:
    admin, user, vehicle = setup
    created = client.post(
        "/api/vehicles",
        headers=bearer(admin),
        json={"make": "Mini", "model": "Cooper", "category": "Hatchback", "price": 0.1, "quantity": 3},
    ).json()
    purchase = _reserve(client, user, created["id"], 3).json()
    assert purchase["purchase_price"] == 0.3  # float math would give 0.30000000000000004


# --------------------------------------------------------------------------
# Customer self-service cancellation
# --------------------------------------------------------------------------
def test_customer_can_cancel_own_reservation_and_stock_returns(client, db_session, setup) -> None:
    admin, user, vehicle = setup
    purchase = _reserve(client, user, vehicle["id"], quantity=2).json()
    assert purchase["can_cancel"] is True
    assert _stock(client, vehicle["id"]) == 1

    response = client.post(f"/api/purchases/{purchase['id']}/cancel", headers=bearer(user), json={"reason": "Changed my mind"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "Cancelled"
    assert body["can_cancel"] is False
    assert body["timeline"][-1]["actor"] == "customer"
    assert _stock(client, vehicle["id"]) == 3
    _assert_consistent(db_session, vehicle["id"], 3)


def test_customer_cannot_cancel_someone_elses_reservation(client, db_session, setup) -> None:
    admin, user, vehicle = setup
    other = register_and_login(client, db_session, email="inv-other@example.com", role="USER")
    purchase = _reserve(client, user, vehicle["id"]).json()
    response = client.post(f"/api/purchases/{purchase['id']}/cancel", headers=bearer(other), json={})
    assert response.status_code == 404
    assert _stock(client, vehicle["id"]) == 2


def test_customer_cannot_cancel_after_payment(client, db_session, setup) -> None:
    admin, user, vehicle = setup
    purchase = _reserve(client, user, vehicle["id"]).json()
    for status in ["Dealer Reviewing", "Confirmed", "Documents Verification", "Finance Approval", "Payment Received"]:
        assert _set_status(client, admin, purchase["id"], status).status_code == 200
    mine = client.get(f"/api/purchases/{purchase['id']}", headers=bearer(user)).json()
    assert mine["can_cancel"] is False
    response = client.post(f"/api/purchases/{purchase['id']}/cancel", headers=bearer(user), json={})
    assert response.status_code == 409
    assert _stock(client, vehicle["id"]) == 2


def test_customer_cancel_requires_auth(client, setup) -> None:
    admin, user, vehicle = setup
    purchase = _reserve(client, user, vehicle["id"]).json()
    assert client.post(f"/api/purchases/{purchase['id']}/cancel", json={}).status_code == 401
