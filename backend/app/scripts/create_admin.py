"""Bootstrap or promote an administrator account.

Public registration can never create administrators, so the first admin is
created from a trusted shell with direct database access:

    # create a new admin (password read from a prompt or ADMIN_PASSWORD)
    python -m app.scripts.create_admin --email owner@example.com --name "Owner"

    # promote an existing account
    python -m app.scripts.create_admin --email owner@example.com --promote
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from pydantic import ValidationError
from app.core.database import SessionLocal
from app.models.user import UserRole
from app.repositories.user_repository import UserRepository
from app.schemas.auth import AdminUserCreate
from app.services.auth_service import AuthService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", default="Administrator")
    parser.add_argument("--promote", action="store_true", help="promote an existing user")
    args = parser.parse_args(argv)

    with SessionLocal() as db:
        repo = UserRepository(db)
        existing = repo.get_user_by_email(args.email)
        if args.promote:
            if not existing:
                print("No user with that email exists.", file=sys.stderr)
                return 1
            if existing.role != UserRole.ADMIN:
                existing.role = UserRole.ADMIN
                existing.token_version = (existing.token_version or 0) + 1
                db.commit()
            print("User is now an administrator.")
            return 0
        if existing:
            print("A user with that email already exists; use --promote.", file=sys.stderr)
            return 1
        password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
        try:
            payload = AdminUserCreate(name=args.name, email=args.email, password=password, role=UserRole.ADMIN)
        except ValidationError as exc:
            # Report what is wrong without echoing the submitted values.
            for error in exc.errors():
                field = ".".join(str(part) for part in error["loc"])
                print(f"Invalid {field}: {error['msg']}", file=sys.stderr)
            return 2
        AuthService(db).create_user_as_admin(payload, email_verified=True)
        print("Administrator created.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
