"""Alembic environment.

The database URL comes from the application settings. Migrations should use a
*direct* or *session-pooler* connection (port 5432), never the transaction
pooler, so set ``MIGRATION_DATABASE_URL`` when ``DATABASE_URL`` points at the
Supabase transaction pooler (port 6543).
"""

import os
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

import app.models  # noqa: E402,F401 - register all models on the metadata
from app.core.database import Base  # noqa: E402
from app.core.settings import get_settings, normalize_database_url  # noqa: E402

migration_url = os.environ.get("MIGRATION_DATABASE_URL")
database_url = normalize_database_url(migration_url) if migration_url else get_settings().database_url
# ConfigParser treats '%' as interpolation; escape it for URL-encoded passwords.
config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))

target_metadata = Base.metadata


def _include_name(name, type_, parent_names) -> bool:
    """Only compare tables this application owns.

    Supabase keeps its own tables (auth, storage, realtime ...) in the same
    database and, depending on the role's search_path, they can be visible to
    reflection. Without this filter ``alembic revision --autogenerate`` would
    propose dropping them.
    """
    if type_ == "table":
        return name in target_metadata.tables
    return True


def _configure_kwargs(url: str) -> dict:
    return {
        "target_metadata": target_metadata,
        "compare_type": True,
        "include_name": _include_name,
        "render_as_batch": url.startswith("sqlite"),
    }


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        **_configure_kwargs(url),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = config.attributes.get("connection")
    if connectable is not None:
        context.configure(connection=connectable, **_configure_kwargs(str(connectable.engine.url)))
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with engine.connect() as connection:
        context.configure(connection=connection, **_configure_kwargs(database_url))
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
