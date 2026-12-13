"""Database engine and session management.

Serverless (Vercel) deployments must not keep connection pools alive between
invocations. With ``DB_POOL_MODE=null`` (the default on Vercel/production)
every request opens a connection, uses it, and closes it, which pairs with
Supabase's *transaction pooler* (port 6543, Supavisor) so the database never
runs out of connections.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.settings import Settings, get_settings


class Base(DeclarativeBase):
    pass


def _uses_transaction_pooler(url: str) -> bool:
    parsed = make_url(url)
    host = parsed.host or ""
    return parsed.port == 6543 or ("pooler.supabase.com" in host and parsed.port != 5432)


def engine_options(settings: Settings) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return ``(create_engine kwargs, DBAPI connect_args)`` for the settings."""
    url = settings.database_url
    kwargs: dict[str, Any] = {"future": True, "pool_pre_ping": True}
    connect_args: dict[str, Any] = {}

    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        # Wait for locks instead of failing immediately under concurrent writes.
        connect_args["timeout"] = 30
    else:
        parsed = make_url(url)
        connect_args["connect_timeout"] = settings.db_connect_timeout
        if "sslmode" not in parsed.query and parsed.host not in {"localhost", "127.0.0.1", None}:
            connect_args["sslmode"] = "require"
        if _uses_transaction_pooler(url):
            # PgBouncer/Supavisor transaction mode does not support prepared statements.
            connect_args["prepare_threshold"] = None
        if settings.db_statement_timeout_ms > 0 and not _uses_transaction_pooler(url):
            # Startup parameters are not forwarded by transaction poolers.
            connect_args["options"] = f"-c statement_timeout={settings.db_statement_timeout_ms}"

    if settings.db_pool_mode == "null":
        kwargs["poolclass"] = NullPool
    elif not url.startswith("sqlite"):
        kwargs.update(pool_size=5, max_overflow=5, pool_recycle=300, pool_timeout=10)
    return kwargs, connect_args


def build_engine(settings: Settings) -> Engine:
    url = settings.database_url
    kwargs, connect_args = engine_options(settings)
    engine = create_engine(url, connect_args=connect_args, **kwargs)

    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _record) -> None:  # pragma: no cover - trivial
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


engine = build_engine(get_settings())
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, class_=Session)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
