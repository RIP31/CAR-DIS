import base64

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.crypto import DecryptionError, FieldCipher, mask_date_of_birth, mask_value
from app.tests.helpers import bearer, register_and_login

KEY_A = b"a" * 32
KEY_B = b"b" * 32


def test_encrypt_decrypt_round_trip() -> None:
    cipher = FieldCipher(KEY_A)
    stored = cipher.encrypt("DL12345678")
    assert stored.startswith("enc:v1:")
    assert "DL12345678" not in stored
    assert cipher.decrypt(stored) == "DL12345678"


def test_encryption_is_randomised() -> None:
    cipher = FieldCipher(KEY_A)
    assert cipher.encrypt("same") != cipher.encrypt("same")


def test_tampering_is_detected() -> None:
    cipher = FieldCipher(KEY_A)
    stored = cipher.encrypt("secret")
    prefix, token = stored.rsplit(":", 1)
    raw = bytearray(base64.urlsafe_b64decode(token))
    raw[-1] ^= 0x01
    tampered = f"{prefix}:{base64.urlsafe_b64encode(bytes(raw)).decode()}"
    with pytest.raises(DecryptionError):
        cipher.decrypt(tampered)


def test_wrong_key_cannot_decrypt() -> None:
    stored = FieldCipher(KEY_A).encrypt("secret")
    with pytest.raises(DecryptionError):
        FieldCipher(KEY_B).decrypt(stored)


def test_key_rotation_reads_old_values() -> None:
    old_value = FieldCipher(KEY_A).encrypt("legacy-id")
    rotated = FieldCipher(KEY_B, [KEY_A])
    assert rotated.decrypt(old_value) == "legacy-id"
    assert rotated.needs_reencryption(old_value)
    assert not rotated.needs_reencryption(rotated.encrypt("x"))


def test_legacy_plaintext_is_returned_unchanged() -> None:
    cipher = FieldCipher(KEY_A)
    assert cipher.decrypt("DL-plain") == "DL-plain"
    assert cipher.needs_reencryption("DL-plain")


def test_masking_helpers() -> None:
    assert mask_value("DL12345678") == "******5678"
    assert mask_value("123") == "***"
    assert mask_value(None) is None
    assert mask_date_of_birth("1990-05-15") == "1990-**-**"
    assert mask_date_of_birth(None) is None


def _make_reservation(client: TestClient, db_session):
    admin = register_and_login(client, db_session, email="pii-admin@example.com", role="ADMIN")
    user = register_and_login(client, db_session, email="pii-user@example.com", role="USER")
    other = register_and_login(client, db_session, email="pii-other@example.com", role="USER")
    vehicle = client.post(
        "/api/vehicles",
        headers=bearer(admin),
        json={"make": "Audi", "model": "A4", "category": "Sedan", "price": 40000, "quantity": 2},
    ).json()
    purchase = client.post(
        "/api/purchases",
        headers=bearer(user),
        json={
            "vehicle_id": vehicle["id"],
            "govt_id_type": "Passport",
            "govt_id_number": "P99887766",
            "driving_license_number": "DL12345678",
            "date_of_birth": "1990-05-15",
        },
    )
    assert purchase.status_code == 201, purchase.text
    return admin, user, other, purchase.json()


def test_pii_is_encrypted_at_rest(client: TestClient, db_session) -> None:
    _, _, _, purchase = _make_reservation(client, db_session)
    row = db_session.execute(
        text("SELECT govt_id_number, driving_license_number, date_of_birth FROM purchases WHERE id = :id"),
        {"id": purchase["id"]},
    ).one()
    for stored in row:
        assert stored.startswith("enc:v1:")
    assert "P99887766" not in str(row) and "DL12345678" not in str(row) and "1990-05-15" not in str(row)


def test_pii_is_masked_in_customer_and_admin_responses(client: TestClient, db_session) -> None:
    admin, user, _, purchase = _make_reservation(client, db_session)
    assert purchase["govt_id_number"] == "*****7766"
    assert purchase["driving_license_number"] == "******5678"
    assert purchase["date_of_birth"] == "1990-**-**"

    for url, token in [
        ("/api/purchases/my-purchases", user),
        ("/api/admin/purchases", admin),
    ]:
        body = client.get(url, headers=bearer(token)).text
        assert "P99887766" not in body and "DL12345678" not in body and "1990-05-15" not in body

    detail = client.get(f"/api/admin/purchases/{purchase['id']}", headers=bearer(admin)).json()
    assert detail["govt_id_number"] == "*****7766"


def test_admin_can_view_full_identity(client: TestClient, db_session) -> None:
    admin, _, _, purchase = _make_reservation(client, db_session)
    response = client.get(f"/api/admin/purchases/{purchase['id']}/identity", headers=bearer(admin))
    assert response.status_code == 200
    body = response.json()
    assert body["govt_id_number"] == "P99887766"
    assert body["driving_license_number"] == "DL12345678"
    assert body["date_of_birth"] == "1990-05-15"


def test_customers_cannot_view_full_identity(client: TestClient, db_session) -> None:
    _, user, other, purchase = _make_reservation(client, db_session)
    for token in (user, other):
        response = client.get(f"/api/admin/purchases/{purchase['id']}/identity", headers=bearer(token))
        assert response.status_code == 403
    assert client.get(f"/api/admin/purchases/{purchase['id']}/identity").status_code == 401


def test_other_customers_cannot_read_reservation(client: TestClient, db_session) -> None:
    _, _, other, purchase = _make_reservation(client, db_session)
    assert client.get(f"/api/purchases/{purchase['id']}", headers=bearer(other)).status_code == 403


def test_pii_not_logged(client: TestClient, db_session, caplog) -> None:
    import logging

    caplog.set_level(logging.DEBUG)
    admin, _, _, purchase = _make_reservation(client, db_session)
    client.get(f"/api/admin/purchases/{purchase['id']}/identity", headers=bearer(admin))
    assert "P99887766" not in caplog.text
    assert "DL12345678" not in caplog.text
