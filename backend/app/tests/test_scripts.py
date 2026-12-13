"""Operational scripts: admin bootstrap and PII encryption backfill."""

from datetime import date, timedelta

from sqlalchemy import text

from app.models.purchase import Purchase
from app.models.user import User, UserRole
from app.scripts import create_admin, encrypt_pii
from app.tests.helpers import DEFAULT_PASSWORD, bearer, create_user, register_and_login


# --------------------------------------------------------------------------- create_admin
def test_create_admin_creates_verified_admin(db_session, monkeypatch, capsys) -> None:
    monkeypatch.setenv("ADMIN_PASSWORD", DEFAULT_PASSWORD)
    assert create_admin.main(["--email", "Owner@Example.com", "--name", "Owner"]) == 0
    db_session.expire_all()
    user = db_session.query(User).filter_by(email="owner@example.com").one()
    assert user.role == UserRole.ADMIN and user.email_verified is True
    assert DEFAULT_PASSWORD not in capsys.readouterr().out


def test_create_admin_refuses_duplicates(db_session, monkeypatch) -> None:
    monkeypatch.setenv("ADMIN_PASSWORD", DEFAULT_PASSWORD)
    create_user(db_session, email="taken@example.com")
    assert create_admin.main(["--email", "taken@example.com"]) == 1


def test_create_admin_rejects_invalid_input_cleanly(db_session, monkeypatch, capsys) -> None:
    monkeypatch.setenv("ADMIN_PASSWORD", "weak")
    assert create_admin.main(["--email", "weak@example.com"]) == 2
    err = capsys.readouterr().err
    assert "Invalid password" in err and "weak" not in err.replace("weak@example.com", "")
    assert db_session.query(User).filter_by(email="weak@example.com").count() == 0


def test_promote_existing_user_revokes_old_tokens(client, db_session) -> None:
    create_user(db_session, email="promote@example.com")
    old = client.post("/api/auth/login", json={"email": "promote@example.com", "password": DEFAULT_PASSWORD}).json()["access_token"]
    client.cookies.clear()
    assert create_admin.main(["--email", "promote@example.com", "--promote"]) == 0
    db_session.expire_all()
    assert db_session.query(User).filter_by(email="promote@example.com").one().role == UserRole.ADMIN
    assert client.get("/api/auth/me", headers=bearer(old)).status_code == 401


def test_promote_missing_user_fails(db_session) -> None:
    assert create_admin.main(["--email", "ghost@example.com", "--promote"]) == 1


# --------------------------------------------------------------------------- encrypt_pii
def _legacy_reservation(client, db_session) -> str:
    admin = register_and_login(client, db_session, email="pii-admin@example.com", role="ADMIN")
    user = register_and_login(client, db_session, email="pii-user@example.com", role="USER")
    vehicle = client.post(
        "/api/vehicles",
        headers=bearer(admin),
        json={"make": "Kia", "model": "EV6", "category": "Electric", "price": 52000, "quantity": 2},
    ).json()
    purchase = client.post(
        "/api/purchases",
        headers=bearer(user),
        json={"vehicle_id": vehicle["id"], "quantity": 1, "preferred_visit_date": str(date.today() + timedelta(days=3))},
    ).json()
    # Simulate rows written before encryption existed.
    db_session.execute(
        text(
            "UPDATE purchases SET govt_id_number = :gid, driving_license_number = :dl, date_of_birth = :dob WHERE id = :id"
        ),
        {"gid": "PASSPORT-99887766", "dl": "N/A", "dob": "1990-04-01", "id": purchase["id"]},
    )
    db_session.commit()
    return purchase["id"]


def _raw(db_session, purchase_id: str) -> dict:
    return dict(
        db_session.execute(
            text("SELECT govt_id_number, driving_license_number, date_of_birth FROM purchases WHERE id = :id"),
            {"id": purchase_id},
        ).mappings().one()
    )


def test_encrypt_pii_dry_run_changes_nothing(client, db_session, capsys) -> None:
    purchase_id = _legacy_reservation(client, db_session)
    before = _raw(db_session, purchase_id)
    assert encrypt_pii.main(["--dry-run"]) == 0
    db_session.expire_all()
    assert _raw(db_session, purchase_id) == before
    out = capsys.readouterr().out
    assert "would be updated" in out and "99887766" not in out


def test_encrypt_pii_encrypts_and_is_idempotent(client, db_session, capsys) -> None:
    purchase_id = _legacy_reservation(client, db_session)
    assert encrypt_pii.main(["--batch-size", "1"]) == 0
    db_session.expire_all()
    raw = _raw(db_session, purchase_id)
    assert raw["govt_id_number"].startswith("enc:v1:")
    assert raw["date_of_birth"].startswith("enc:v1:")
    assert raw["driving_license_number"] is None  # placeholder cleared
    assert "99887766" not in str(raw)

    # Application still reads the original values through the ORM.
    purchase = db_session.get(Purchase, purchase_id)
    assert purchase.govt_id_number == "PASSPORT-99887766"
    assert purchase.date_of_birth == "1990-04-01"

    capsys.readouterr()
    assert encrypt_pii.main([]) == 0
    assert capsys.readouterr().out.startswith("0 of 1 ")
    db_session.expire_all()
    assert _raw(db_session, purchase_id)["govt_id_number"] == raw["govt_id_number"]
