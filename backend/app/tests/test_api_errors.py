"""Invalid input must produce meaningful 4xx responses, never raw 500s."""

import pytest
from fastapi.testclient import TestClient

from app.tests.helpers import bearer, register_and_login


@pytest.fixture
def ctx(client: TestClient, db_session):
    admin = register_and_login(client, db_session, email="err-admin@example.com", role="ADMIN")
    user = register_and_login(client, db_session, email="err-user@example.com", role="USER")
    vehicle = client.post(
        "/api/vehicles",
        headers=bearer(admin),
        json={"make": "Volvo", "model": "XC90", "category": "SUV", "price": 70000, "quantity": 1},
    ).json()
    return admin, user, vehicle


def _assert_error(response, status_code: int) -> dict:
    assert response.status_code == status_code, response.text
    body = response.json()
    assert isinstance(body["detail"], str) and body["detail"]
    assert "code" in body
    assert "Traceback" not in response.text and "sqlalchemy" not in response.text.lower()
    return body


def test_wishlist_nonexistent_vehicle_is_404(client, ctx) -> None:
    _, user, _ = ctx
    _assert_error(client.post("/api/wishlist/does-not-exist", headers=bearer(user)), 404)


def test_wishlist_toggle_is_idempotent_pairwise(client, ctx) -> None:
    _, user, vehicle = ctx
    assert client.post(f"/api/wishlist/{vehicle['id']}", headers=bearer(user)).json() == {"action": "added"}
    assert client.post(f"/api/wishlist/{vehicle['id']}", headers=bearer(user)).json() == {"action": "removed"}
    assert client.get("/api/wishlist/count", headers=bearer(user)).json()["count"] == 0


def test_wishlist_survives_vehicle_deletion(client, ctx) -> None:
    admin, user, vehicle = ctx
    client.post(f"/api/wishlist/{vehicle['id']}", headers=bearer(user))
    client.delete(f"/api/vehicles/{vehicle['id']}", headers=bearer(admin))
    response = client.get("/api/wishlist", headers=bearer(user))
    assert response.status_code == 200
    assert response.json() == []


def test_invalid_vehicle_id_is_404(client) -> None:
    _assert_error(client.get("/api/vehicles/not-a-real-id"), 404)


def test_invalid_reservation_id_is_404(client, ctx) -> None:
    admin, user, _ = ctx
    _assert_error(client.get("/api/purchases/nope", headers=bearer(user)), 404)
    _assert_error(
        client.patch("/api/admin/purchases/nope/status", headers=bearer(admin), json={"status": "Confirmed"}), 404
    )
    _assert_error(client.post("/api/purchases/nope/cancel", headers=bearer(user)), 404)


def test_reservation_for_missing_vehicle_is_404(client, ctx) -> None:
    _, user, _ = ctx
    _assert_error(client.post("/api/purchases", headers=bearer(user), json={"vehicle_id": "missing"}), 404)


def test_malformed_payload_is_422_with_readable_detail(client, ctx) -> None:
    admin, _, _ = ctx
    body = _assert_error(
        client.post("/api/vehicles", headers=bearer(admin), json={"make": "", "price": -5}), 422
    )
    assert body["code"] == "validation_error"
    fields = {e["field"] for e in body["errors"]}
    assert {"make", "price", "model"} <= fields


def test_validation_errors_do_not_echo_input(client) -> None:
    response = client.post(
        "/api/auth/register",
        json={"name": "X", "email": "not-an-email", "password": "SuperSecretValue1"},
    )
    assert response.status_code == 422
    assert "SuperSecretValue1" not in response.text


def test_invalid_json_is_422(client, ctx) -> None:
    admin, _, _ = ctx
    response = client.post(
        "/api/vehicles", headers={**bearer(admin), "Content-Type": "application/json"}, content="{not json"
    )
    _assert_error(response, 422)


def test_bad_query_values_are_422(client) -> None:
    _assert_error(client.get("/api/vehicles?limit=0"), 422)
    _assert_error(client.get("/api/vehicles?limit=100000"), 422)
    _assert_error(client.get("/api/vehicles/search?min_price=-1"), 422)


def test_min_price_above_max_price_is_400(client) -> None:
    _assert_error(client.get("/api/vehicles/search?min_price=500&max_price=100"), 400)


def test_search_treats_wildcards_literally(client, ctx) -> None:
    response = client.get("/api/vehicles/search?make=%25")
    assert response.status_code == 200
    assert response.json() == []


def test_image_url_must_be_http(client, ctx) -> None:
    admin, _, _ = ctx
    _assert_error(
        client.post(
            "/api/vehicles",
            headers=bearer(admin),
            json={"make": "A", "model": "B", "category": "C", "price": 1, "quantity": 1, "image_url": "javascript:alert(1)"},
        ),
        422,
    )


def test_unknown_route_and_method(client) -> None:
    _assert_error(client.get("/api/does-not-exist"), 404)
    _assert_error(client.delete("/api/vehicles"), 405)


def test_legacy_purchase_endpoint_removed(client, ctx) -> None:
    _, user, vehicle = ctx
    response = client.post(f"/api/vehicles/{vehicle['id']}/purchase", headers=bearer(user))
    assert response.status_code in (404, 405)


def test_callback_validation(client, ctx) -> None:
    _, _, vehicle = ctx
    _assert_error(client.post("/api/callbacks", json={"name": "A", "phone": "abc", "preferred_time": "AM"}), 422)
    _assert_error(
        client.post("/api/callbacks", json={"name": "A", "phone": "+1 555 0100", "preferred_time": "AM", "message": "x" * 501}),
        422,
    )
    _assert_error(
        client.post("/api/callbacks", json={"name": "A", "phone": "+1 555 0100", "preferred_time": "AM", "vehicle_id": "missing"}),
        404,
    )
    ok = client.post(
        "/api/callbacks",
        json={"name": "A", "phone": "+1 555 0100", "preferred_time": "AM", "vehicle_id": vehicle["id"]},
    )
    assert ok.status_code == 201


def test_callbacks_list_is_admin_only_and_paginated(client, ctx) -> None:
    admin, user, _ = ctx
    for i in range(3):
        client.post("/api/callbacks", json={"name": f"N{i}", "phone": "+1 555 0100", "preferred_time": "AM"})
    assert client.get("/api/callbacks", headers=bearer(user)).status_code == 403
    response = client.get("/api/callbacks?limit=2", headers=bearer(admin))
    assert len(response.json()) == 2
    assert response.headers["X-Total-Count"] == "3"


def test_notifications_of_other_users_are_hidden(client, ctx, db_session) -> None:
    _, user, vehicle = ctx
    client.post("/api/purchases", headers=bearer(user), json={"vehicle_id": vehicle["id"]})
    notification = client.get("/api/notifications", headers=bearer(user)).json()[0]
    other = register_and_login(client, db_session, email="err-other@example.com")
    _assert_error(client.post(f"/api/notifications/{notification['id']}/read", headers=bearer(other)), 404)


def test_mark_all_notifications_read(client, ctx) -> None:
    _, user, vehicle = ctx
    client.post("/api/purchases", headers=bearer(user), json={"vehicle_id": vehicle["id"]})
    assert client.post("/api/notifications/read-all", headers=bearer(user)).status_code == 204
    assert all(n["is_read"] for n in client.get("/api/notifications", headers=bearer(user)).json())


def test_reservation_input_validation(client, ctx) -> None:
    _, user, vehicle = ctx
    cases = [
        {"vehicle_id": vehicle["id"], "quantity": 0},
        {"vehicle_id": vehicle["id"], "phone": "call me"},
        {"vehicle_id": vehicle["id"], "preferred_visit_date": "2000-01-01"},
        {"vehicle_id": vehicle["id"], "preferred_visit_time": "25:99"},
        {"vehicle_id": vehicle["id"], "date_of_birth": "2999-01-01"},
        {"vehicle_id": vehicle["id"], "govt_id_number": "enc:v1:abc:def"},
    ]
    for payload in cases:
        _assert_error(client.post("/api/purchases", headers=bearer(user), json=payload), 422)


def test_twelve_hour_visit_time_is_accepted(client, ctx) -> None:
    _, user, vehicle = ctx
    response = client.post(
        "/api/purchases",
        headers=bearer(user),
        json={"vehicle_id": vehicle["id"], "preferred_visit_time": "03:00 PM", "phone": ""},
    )
    assert response.status_code == 201, response.text
    assert response.json()["preferred_visit_time"] == "15:00"
    assert response.json()["phone"] is None


def test_database_errors_are_not_leaked(client, ctx, monkeypatch) -> None:
    from sqlalchemy.exc import OperationalError

    from app.services import vehicle_service

    def boom(*args, **kwargs):
        raise OperationalError("SELECT secret_table", {}, Exception("password=hunter2"))

    monkeypatch.setattr(vehicle_service.VehicleService, "get_all_vehicles", boom)
    response = client.get("/api/vehicles")
    body = _assert_error(response, 503)
    assert "hunter2" not in response.text and "secret_table" not in response.text
    assert response.headers["Retry-After"]
    assert body["code"] == "service_unavailable"


def test_unexpected_errors_are_generic_500(client, monkeypatch) -> None:
    from app.services import vehicle_service

    def boom(*args, **kwargs):
        raise RuntimeError("internal detail that must not leak")

    monkeypatch.setattr(vehicle_service.VehicleService, "get_all_vehicles", boom)
    with TestClient(client.app, raise_server_exceptions=False) as raw_client:
        response = raw_client.get("/api/vehicles")
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error", "code": "internal_error"}
