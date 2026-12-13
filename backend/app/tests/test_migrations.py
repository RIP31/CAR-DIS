"""Alembic migrations must build exactly the schema the models describe."""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

import app.models  # noqa: F401
from app.core.database import Base

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _alembic_config(url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return config


@pytest.fixture
def migration_url(tmp_path, monkeypatch):
    url = os.environ.get("TEST_MIGRATION_DATABASE_URL") or f"sqlite+pysqlite:///{tmp_path.as_posix()}/migrations.db"
    monkeypatch.setenv("MIGRATION_DATABASE_URL", url)
    yield url
    if os.environ.get("TEST_MIGRATION_DATABASE_URL"):
        command.downgrade(_alembic_config(url), "base")


def _schema_diff(url: str):
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(connection, opts={"compare_type": True})
            return compare_metadata(context, Base.metadata)
    finally:
        engine.dispose()


def test_upgrade_matches_models(migration_url) -> None:
    command.upgrade(_alembic_config(migration_url), "head")
    diff = _schema_diff(migration_url)
    assert diff == [], f"Models and migrations differ: {diff}"


def test_downgrade_and_reupgrade(migration_url) -> None:
    config = _alembic_config(migration_url)
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    engine = create_engine(migration_url)
    tables = set(inspect(engine).get_table_names()) - {"alembic_version"}
    engine.dispose()
    assert tables == set()
    command.upgrade(config, "head")
    assert _schema_diff(migration_url) == []


def test_upgrade_preserves_existing_rows(migration_url) -> None:
    """Data written under the original schema survives every later migration."""
    config = _alembic_config(migration_url)
    command.upgrade(config, "0001_initial")
    engine = create_engine(migration_url)
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO users (id, name, email, hashed_password, role, created_at, updated_at) "
            "VALUES ('u1', 'Legacy', 'legacy@example.com', 'x', 'USER', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        conn.execute(text(
            "INSERT INTO vehicles (id, make, model, category, price, quantity, year, fuel_type, transmission, "
            "description, created_at, updated_at) VALUES ('v1', 'BMW', 'X5', 'SUV', 65000.5, 3, 2024, 'Petrol', "
            "'Automatic', NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        conn.execute(text(
            "INSERT INTO purchases (id, user_id, customer_name, customer_email, vehicle_id, vehicle_name, "
            "manufacturer, model, variant, purchase_price, quantity, invoice_number, status, purchase_date, "
            "created_at, updated_at, reservation_number, govt_id_number, date_of_birth, preferred_visit_date, "
            "preferred_visit_time, expected_delivery_date, timeline, reservation_status) VALUES ('p1', 'u1', "
            "'Legacy', 'legacy@example.com', 'v1', 'BMW X5', 'BMW', 'X5', 'Standard', 65000.5, 1, 'INV-1', "
            "'DEALER_REVIEWING', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 'RES-1', 'ID-1234', "
            "'1990-05-15', '2026-07-20', '14:00', 'N/A', "
            "'[{\"status\": \"Reservation Submitted\", \"timestamp\": \"2026-01-01T00:00:00+00:00\", \"note\": \"n\"}]', "
            "'Dealer Reviewing')"
        ))
    engine.dispose()

    command.upgrade(config, "head")

    engine = create_engine(migration_url)
    with engine.connect() as conn:
        user = conn.execute(text("SELECT email, token_version, email_verified FROM users")).one()
        assert user.email == "legacy@example.com"
        assert user.token_version == 0
        assert bool(user.email_verified) is True  # existing accounts are not locked out
        purchase = conn.execute(text("SELECT govt_id_number, date_of_birth FROM purchases")).one()
        assert purchase.govt_id_number == "ID-1234"  # plaintext kept until encrypt_pii runs
        assert conn.execute(text("SELECT COUNT(*) FROM vehicles")).scalar() == 1
    engine.dispose()

    # Typed conversions (read through SQLAlchemy types).
    from datetime import date, time
    from decimal import Decimal

    from sqlalchemy.orm import Session

    from app.models.purchase import Purchase
    from app.models.vehicle import Vehicle

    engine = create_engine(migration_url)
    with Session(engine) as session:
        purchase = session.get(Purchase, "p1")
        assert purchase.preferred_visit_date == date(2026, 7, 20)
        assert purchase.preferred_visit_time == time(14, 0)
        assert purchase.expected_delivery_date is None  # 'N/A' -> NULL
        assert isinstance(purchase.timeline, list)
        assert purchase.timeline[0]["status"] == "Reservation Submitted"
        assert purchase.purchase_price == Decimal("65000.50")
        assert session.get(Vehicle, "v1").price == Decimal("65000.50")
    engine.dispose()
