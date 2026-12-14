"""Data integrity: exact money, real dates/times, JSON timeline, constraints, indexes.

* vehicles.price, purchases.purchase_price: FLOAT -> NUMERIC (exact decimals)
* vehicles.description: VARCHAR(1000) -> TEXT
* purchases.preferred_visit_date / expected_delivery_date: VARCHAR -> DATE
* purchases.preferred_visit_time: VARCHAR -> TIME
* purchases.timeline: VARCHAR(4000) holding JSON text -> JSONB (PostgreSQL) / JSON
* CHECK constraints: stock never negative, prices positive, quantity >= 1
* indexes for common filters and orderings

Existing rows are converted in Python, never dropped. Values that cannot be
parsed (e.g. "N/A" or free text) become NULL and the original text is kept as
an extra timeline entry so no customer information is lost.

Revision ID: 0003_data_integrity
Revises: 0002_auth_and_pii
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timezone
from typing import Any, Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_data_integrity"
down_revision: Union[str, Sequence[str], None] = "0002_auth_and_pii"
branch_labels = None
depends_on = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
_TIME_12H = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*([AaPp][Mm])\s*$")
_EMPTY = {"", "n/a", "na", "none", "null", "-"}


def _parse_date(raw: Any) -> date | None:
    if raw is None or str(raw).strip().lower() in _EMPTY:
        return None
    if isinstance(raw, date):
        return raw
    text = str(raw).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    raise ValueError(text)


def _parse_time(raw: Any) -> time | None:
    if raw is None or str(raw).strip().lower() in _EMPTY:
        return None
    if isinstance(raw, time):
        return raw
    text = str(raw).strip()
    match = _TIME_12H.match(text)
    if match:
        hour, minute, meridiem = int(match.group(1)), int(match.group(2)), match.group(3).upper()
        if 1 <= hour <= 12 and 0 <= minute < 60:
            return time(hour % 12 + (12 if meridiem == "PM" else 0), minute)
        raise ValueError(text)
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    raise ValueError(text)


def _parse_timeline(raw: Any, status: str | None, created_at: Any) -> list[dict]:
    if raw is None or str(raw).strip() == "":
        return []

    if isinstance(raw, list):
        value = raw
    else:
        try:
            value = json.loads(raw)
        except (TypeError, ValueError):
            value = None

    if isinstance(value, list) and all(isinstance(entry, dict) for entry in value):
        return value

    stamp = created_at.isoformat() if hasattr(created_at, "isoformat") else str(created_at or "")

    if isinstance(value, list):
        original = json.dumps(value, ensure_ascii=False, default=str)
    else:
        original = str(raw)

    return [{
        "status": status or "Unknown",
        "timestamp": stamp,
        "note": f"Legacy timeline preserved during migration: {original}",
        "actor": "migration",
    }]

def upgrade() -> None:
    bind = op.get_bind()

    # 1. Repair rows that would violate the new constraints (only possible via
    #    the old overselling race). Stock cannot be below zero.
    clamped = bind.execute(sa.text("UPDATE vehicles SET quantity = 0 WHERE quantity < 0")).rowcount
    if clamped:
        print(f"[0003] clamped {clamped} vehicle(s) with negative stock to 0")

    # 2. Typed shadow columns for purchases.
    with op.batch_alter_table("purchases") as batch:
        batch.add_column(sa.Column("preferred_visit_date_new", sa.Date(), nullable=True))
        batch.add_column(sa.Column("preferred_visit_time_new", sa.Time(), nullable=True))
        batch.add_column(sa.Column("expected_delivery_date_new", sa.Date(), nullable=True))
        batch.add_column(sa.Column("timeline_new", JSON_TYPE, nullable=True))

    purchases = sa.table(
        "purchases",
        sa.column("id", sa.String),
        sa.column("preferred_visit_date_new", sa.Date),
        sa.column("preferred_visit_time_new", sa.Time),
        sa.column("expected_delivery_date_new", sa.Date),
        sa.column("timeline_new", JSON_TYPE),
    )
    rows = bind.execute(
        sa.text(
            "SELECT id, preferred_visit_date, preferred_visit_time, expected_delivery_date, "
            "timeline, reservation_status, created_at FROM purchases"
        )
    ).mappings().all()
    for row in rows:
        timeline = _parse_timeline(row["timeline"], row["reservation_status"], row["created_at"])
        values: dict[str, Any] = {}
        for column, parser in (
            ("preferred_visit_date", _parse_date),
            ("preferred_visit_time", _parse_time),
            ("expected_delivery_date", _parse_date),
        ):
            try:
                values[f"{column}_new"] = parser(row[column])
            except ValueError:
                values[f"{column}_new"] = None
                timeline.append({
                    "status": row["reservation_status"] or "Unknown",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "note": f"Legacy {column.replace('_', ' ')} preserved during migration: {row[column]}",
                    "actor": "migration",
                })
        values["timeline_new"] = timeline
        bind.execute(purchases.update().where(purchases.c.id == row["id"]).values(**values))

    # 3. Swap the columns and tighten types/constraints.
    with op.batch_alter_table("purchases") as batch:
        for column in ("preferred_visit_date", "preferred_visit_time", "expected_delivery_date", "timeline"):
            batch.drop_column(column)
        for column in ("preferred_visit_date", "preferred_visit_time", "expected_delivery_date", "timeline"):
            batch.alter_column(f"{column}_new", new_column_name=column)
        batch.alter_column(
            "purchase_price",
            existing_type=sa.Float(),
            type_=sa.Numeric(14, 2),
            existing_nullable=False,
            postgresql_using="round(purchase_price::numeric, 2)",
        )
        batch.create_check_constraint("ck_purchases_quantity_positive", "quantity >= 1")
        batch.create_check_constraint("ck_purchases_price_non_negative", "purchase_price >= 0")
        batch.create_index("ix_purchases_status", ["status"], unique=False)
        batch.create_index("ix_purchases_created_at", ["created_at"], unique=False)

    with op.batch_alter_table("vehicles") as batch:
        batch.alter_column(
            "price",
            existing_type=sa.Float(),
            type_=sa.Numeric(12, 2),
            existing_nullable=False,
            postgresql_using="round(price::numeric, 2)",
        )
        batch.alter_column("description", existing_type=sa.String(length=1000), type_=sa.Text(), existing_nullable=True)
        batch.create_check_constraint("ck_vehicles_quantity_non_negative", "quantity >= 0")
        batch.create_check_constraint("ck_vehicles_price_positive", "price > 0")
        batch.create_index("ix_vehicles_price", ["price"], unique=False)
        batch.create_index("ix_vehicles_created_at", ["created_at"], unique=False)

    op.create_index("ix_notifications_user_created", "notifications", ["user_id", "created_at"], unique=False)
    op.create_index("ix_callback_requests_created_at", "callback_requests", ["created_at"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    op.drop_index("ix_callback_requests_created_at", table_name="callback_requests")
    op.drop_index("ix_notifications_user_created", table_name="notifications")

    too_long = bind.execute(sa.text("SELECT COUNT(*) FROM vehicles WHERE LENGTH(description) > 1000")).scalar()
    if too_long:
        raise RuntimeError("Cannot downgrade: some vehicle descriptions exceed 1000 characters.")

    with op.batch_alter_table("vehicles") as batch:
        batch.drop_index("ix_vehicles_created_at")
        batch.drop_index("ix_vehicles_price")
        batch.drop_constraint("ck_vehicles_price_positive", type_="check")
        batch.drop_constraint("ck_vehicles_quantity_non_negative", type_="check")
        batch.alter_column("description", existing_type=sa.Text(), type_=sa.String(length=1000), existing_nullable=True)
        batch.alter_column("price", existing_type=sa.Numeric(12, 2), type_=sa.Float(), existing_nullable=False)

    with op.batch_alter_table("purchases") as batch:
        batch.add_column(sa.Column("preferred_visit_date_old", sa.String(length=100), nullable=True))
        batch.add_column(sa.Column("preferred_visit_time_old", sa.String(length=100), nullable=True))
        batch.add_column(sa.Column("expected_delivery_date_old", sa.String(length=100), nullable=True))
        batch.add_column(sa.Column("timeline_old", sa.String(length=4000), nullable=True))

    purchases = sa.table(
        "purchases",
        sa.column("id", sa.String),
        sa.column("preferred_visit_date", sa.Date),
        sa.column("preferred_visit_time", sa.Time),
        sa.column("expected_delivery_date", sa.Date),
        sa.column("timeline", JSON_TYPE),
    )
    rows = bind.execute(sa.select(purchases)).mappings().all()
    for row in rows:
        timeline_text = json.dumps(row["timeline"]) if row["timeline"] is not None else None
        if timeline_text and len(timeline_text) > 4000:
            raise RuntimeError(
                f"Cannot downgrade: reservation {row['id']} has a timeline longer than 4000 characters."
            )
        bind.execute(
            sa.text(
                "UPDATE purchases SET preferred_visit_date_old = :d, preferred_visit_time_old = :t, "
                "expected_delivery_date_old = :e, timeline_old = :tl WHERE id = :id"
            ),
            {
                "d": row["preferred_visit_date"].isoformat() if row["preferred_visit_date"] else None,
                "t": row["preferred_visit_time"].strftime("%H:%M") if row["preferred_visit_time"] else None,
                "e": row["expected_delivery_date"].isoformat() if row["expected_delivery_date"] else None,
                "tl": timeline_text,
                "id": row["id"],
            },
        )

    with op.batch_alter_table("purchases") as batch:
        batch.drop_index("ix_purchases_created_at")
        batch.drop_index("ix_purchases_status")
        batch.drop_constraint("ck_purchases_price_non_negative", type_="check")
        batch.drop_constraint("ck_purchases_quantity_positive", type_="check")
        batch.alter_column("purchase_price", existing_type=sa.Numeric(14, 2), type_=sa.Float(), existing_nullable=False)
        for column in ("preferred_visit_date", "preferred_visit_time", "expected_delivery_date", "timeline"):
            batch.drop_column(column)
        for column in ("preferred_visit_date", "preferred_visit_time", "expected_delivery_date", "timeline"):
            batch.alter_column(f"{column}_old", new_column_name=column)
