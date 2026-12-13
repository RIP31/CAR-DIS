"""Align purchases.status with the model (VARCHAR(22)).

Databases created by ``0001_initial`` already have VARCHAR(22). Databases that
predate Alembic (the original Supabase database, created by
``Base.metadata.create_all``) have VARCHAR(50), which made ``alembic check``
report drift. Every allowed status name fits in 22 characters; the upgrade
refuses to run if any stored value does not, so no data can be truncated.

Revision ID: 0005_purchase_status_length
Revises: 0004_user_tokens
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005_purchase_status_length"
down_revision: Union[str, Sequence[str], None] = "0004_user_tokens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

STATUS_LENGTH = 22


def upgrade() -> None:
    too_long = op.get_bind().execute(
        sa.text("SELECT count(*) FROM purchases WHERE length(status) > :n"), {"n": STATUS_LENGTH}
    ).scalar_one()
    if too_long:
        raise RuntimeError(
            f"{too_long} purchase(s) have a status longer than {STATUS_LENGTH} characters; fix them before migrating"
        )
    with op.batch_alter_table("purchases") as batch:
        batch.alter_column(
            "status",
            existing_type=sa.String(length=50),
            type_=sa.String(length=STATUS_LENGTH),
            existing_nullable=False,
        )


def downgrade() -> None:
    # Widening back to 50 would make fresh databases differ from 0001_initial;
    # the narrower column holds every valid value, so nothing to undo.
    pass
