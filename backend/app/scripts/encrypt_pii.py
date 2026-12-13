"""Encrypt legacy plaintext identity fields and rotate retired keys.

Safe to run repeatedly (idempotent) and in batches. It never prints values.

    python -m app.scripts.encrypt_pii --dry-run
    python -m app.scripts.encrypt_pii

Run it after deploying the PII encryption release and setting
``PII_ENCRYPTION_KEY``. Back up the database first.
"""

from __future__ import annotations

import argparse

from sqlalchemy import text

from app.core.crypto import get_cipher
from app.core.database import SessionLocal

FIELDS = ("govt_id_number", "driving_license_number", "date_of_birth")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--batch-size", type=int, default=200)
    args = parser.parse_args(argv)

    cipher = get_cipher()
    updated_rows = 0
    with SessionLocal() as db:
        # Raw SQL so we see stored (possibly plaintext) values, bypassing the TypeDecorator.
        rows = db.execute(
            text(f"SELECT id, {', '.join(FIELDS)} FROM purchases")
        ).mappings().all()
        for index, row in enumerate(rows, start=1):
            changes = {}
            for field in FIELDS:
                stored = row[field]
                if stored in (None, "", "N/A"):
                    if stored in ("", "N/A"):
                        changes[field] = None
                    continue
                if cipher.needs_reencryption(stored):
                    plaintext = cipher.decrypt(stored)
                    changes[field] = cipher.encrypt(plaintext)
            if changes:
                updated_rows += 1
                if not args.dry_run:
                    assignments = ", ".join(f"{f} = :{f}" for f in changes)
                    db.execute(text(f"UPDATE purchases SET {assignments} WHERE id = :id"), {**changes, "id": row["id"]})
            if not args.dry_run and index % args.batch_size == 0:
                db.commit()
        if not args.dry_run:
            db.commit()
    action = "would be updated" if args.dry_run else "updated"
    print(f"{updated_rows} of {len(rows)} reservation rows {action}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
