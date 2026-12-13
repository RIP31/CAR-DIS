"""Auth hardening and PII column sizes.

* users.token_version – revokes tokens on role/password change
* users.email_verified – existing accounts are marked verified so nobody is locked out
* index on users.role
* widen identity columns so AES-GCM ciphertext fits (existing plaintext is kept;
  run ``python -m app.scripts.encrypt_pii`` afterwards to encrypt it)

Revision ID: 0002_auth_and_pii
Revises: 0001_initial
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_auth_and_pii"
down_revision: Union[str, Sequence[str], None] = "0001_initial"
branch_labels = None
depends_on = None

PII_COLUMNS = ("govt_id_number", "driving_license_number", "date_of_birth")


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("token_version", sa.Integer(), nullable=False, server_default=sa.text("0")))
        batch.add_column(sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.true()))
        batch.create_index("ix_users_role", ["role"], unique=False)
    # New accounts start unverified.
    with op.batch_alter_table("users") as batch:
        batch.alter_column("email_verified", server_default=sa.false())

    with op.batch_alter_table("purchases") as batch:
        for column in PII_COLUMNS:
            batch.alter_column(column, existing_type=sa.String(length=100), type_=sa.String(length=512), existing_nullable=True)


def downgrade() -> None:
    # Encrypted values may be longer than 100 characters; refuse to truncate them.
    bind = op.get_bind()
    for column in PII_COLUMNS:
        too_long = bind.execute(
            sa.text(f"SELECT COUNT(*) FROM purchases WHERE LENGTH({column}) > 100")
        ).scalar()
        if too_long:
            raise RuntimeError(
                f"Cannot downgrade: purchases.{column} contains encrypted values longer than "
                "100 characters. Decrypt them first or restore from backup."
            )
    with op.batch_alter_table("purchases") as batch:
        for column in PII_COLUMNS:
            batch.alter_column(column, existing_type=sa.String(length=512), type_=sa.String(length=100), existing_nullable=True)
    with op.batch_alter_table("users") as batch:
        batch.drop_index("ix_users_role")
        batch.drop_column("email_verified")
        batch.drop_column("token_version")
