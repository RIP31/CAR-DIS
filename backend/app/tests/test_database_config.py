from sqlalchemy.pool import NullPool

from app.core.database import engine_options
from app.core.settings import Settings, normalize_database_url

POOLER = "postgresql+psycopg://postgres.ref:pw@aws-0-eu-west-1.pooler.supabase.com:6543/postgres"
SESSION = "postgresql+psycopg://postgres.ref:pw@aws-0-eu-west-1.pooler.supabase.com:5432/postgres"
DIRECT = "postgresql+psycopg://postgres:pw@db.ref.supabase.co:5432/postgres"


def test_transaction_pooler_uses_nullpool_and_disables_prepared_statements() -> None:
    kwargs, connect_args = engine_options(Settings(database_url=POOLER, db_pool_mode="null"))
    assert kwargs["poolclass"] is NullPool
    assert connect_args["prepare_threshold"] is None
    assert connect_args["sslmode"] == "require"
    assert connect_args["connect_timeout"] == 10
    assert "options" not in connect_args  # startup params are not forwarded by poolers


def test_session_pooler_keeps_prepared_statements_and_sets_timeout() -> None:
    _, connect_args = engine_options(Settings(database_url=SESSION, db_pool_mode="null"))
    assert "prepare_threshold" not in connect_args
    assert "statement_timeout" in connect_args["options"]


def test_queue_pool_for_long_running_servers() -> None:
    kwargs, _ = engine_options(Settings(database_url=DIRECT, db_pool_mode="queue"))
    assert "poolclass" not in kwargs
    assert kwargs["pool_size"] == 5
    assert kwargs["pool_pre_ping"] is True


def test_explicit_sslmode_is_respected() -> None:
    _, connect_args = engine_options(Settings(database_url=DIRECT + "?sslmode=verify-full"))
    assert "sslmode" not in connect_args


def test_local_postgres_does_not_force_ssl() -> None:
    _, connect_args = engine_options(Settings(database_url="postgresql+psycopg://u:p@localhost:5432/db"))
    assert "sslmode" not in connect_args


def test_url_normalization() -> None:
    assert normalize_database_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_database_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_database_url("sqlite:///x.db") == "sqlite:///x.db"
