import base64

import pytest

from app.core.settings import ConfigurationError, build_settings

STRONG_SECRET = "x" * 48
PII_KEY = base64.urlsafe_b64encode(b"k" * 32).decode()


def production_env(**overrides):
    env = {
        "APP_ENV": "production",
        "DATABASE_URL": "postgresql://user:pass@db.example.com:6543/postgres",
        "JWT_SECRET_KEY": STRONG_SECRET,
        "PII_ENCRYPTION_KEY": PII_KEY,
        "REDIS_URL": "rediss://default:token@example.upstash.io:6379",
        "EMAIL_PROVIDER": "resend",
        "RESEND_API_KEY": "re_test",
        "FRONTEND_BASE_URL": "https://cardis.example.com",
        "CORS_ORIGINS": "https://cardis.example.com",
    }
    env.update(overrides)
    return {k: v for k, v in env.items() if v is not None}


def test_valid_production_settings() -> None:
    settings = build_settings(production_env())
    assert settings.is_production
    assert settings.app_debug is False
    assert settings.docs_enabled is False
    assert settings.cookie_secure is True
    assert settings.db_pool_mode == "null"
    assert settings.database_url.startswith("postgresql+psycopg://")


@pytest.mark.parametrize(
    "secret",
    [None, "", "change-me", "super-secret-key-for-local-dev", "short-secret"],
)
def test_production_refuses_weak_jwt_secret(secret) -> None:
    with pytest.raises(ConfigurationError, match="JWT_SECRET_KEY"):
        build_settings(production_env(JWT_SECRET_KEY=secret))


def test_production_refuses_debug() -> None:
    with pytest.raises(ConfigurationError, match="APP_DEBUG"):
        build_settings(production_env(APP_DEBUG="true"))


def test_production_requires_database_url() -> None:
    with pytest.raises(ConfigurationError, match="DATABASE_URL"):
        build_settings(production_env(DATABASE_URL=None))


def test_production_refuses_sqlite() -> None:
    with pytest.raises(ConfigurationError, match="SQLite"):
        build_settings(production_env(DATABASE_URL="sqlite:///./x.db"))


def test_production_requires_pii_key() -> None:
    with pytest.raises(ConfigurationError, match="PII_ENCRYPTION_KEY"):
        build_settings(production_env(PII_ENCRYPTION_KEY=None))


def test_invalid_pii_key_is_rejected() -> None:
    with pytest.raises(ConfigurationError, match="32-byte"):
        build_settings(production_env(PII_ENCRYPTION_KEY="not-a-key"))


def test_production_requires_shared_rate_limit_store() -> None:
    with pytest.raises(ConfigurationError, match="Redis"):
        build_settings(production_env(REDIS_URL=None))


def test_production_refuses_wildcard_cors() -> None:
    with pytest.raises(ConfigurationError, match="CORS"):
        build_settings(production_env(CORS_ORIGINS="*"))


def test_production_refuses_insecure_cookies() -> None:
    with pytest.raises(ConfigurationError, match="COOKIE_SECURE"):
        build_settings(production_env(COOKIE_SECURE="false"))


def test_production_refuses_auto_create_schema() -> None:
    with pytest.raises(ConfigurationError, match="AUTO_CREATE_SCHEMA"):
        build_settings(production_env(AUTO_CREATE_SCHEMA="true"))


def test_vercel_defaults_to_production() -> None:
    env = production_env(APP_ENV=None, VERCEL="1")
    assert build_settings(env).is_production


def test_vercel_refuses_development_mode() -> None:
    with pytest.raises(ConfigurationError, match="Vercel"):
        build_settings({"VERCEL": "1", "APP_ENV": "development"})


def test_vercel_without_secrets_refuses_to_start() -> None:
    with pytest.raises(ConfigurationError):
        build_settings({"VERCEL": "1"})


def test_development_never_uses_placeholder_secret() -> None:
    settings = build_settings({"APP_ENV": "development", "JWT_SECRET_KEY": "change-me"})
    assert settings.jwt_secret_key != "change-me"
    assert len(settings.jwt_secret_key) >= 32
    assert settings.app_debug is False


def test_development_defaults_are_usable() -> None:
    settings = build_settings({})
    assert settings.app_env == "development"
    assert settings.docs_enabled is True
    assert settings.database_url.startswith("sqlite")


def test_secrets_are_not_in_repr() -> None:
    settings = build_settings(production_env())
    text = repr(settings)
    assert STRONG_SECRET not in text
    assert PII_KEY not in text


@pytest.mark.parametrize("value", ["<generate-a-random-64-char-secret>", "change-me", "  SECRET  "])
def test_production_rejects_placeholder_secrets(value) -> None:
    with pytest.raises(ConfigurationError, match="placeholder"):
        build_settings(production_env(JWT_SECRET_KEY=value))


def test_development_replaces_template_placeholder() -> None:
    settings = build_settings({"APP_ENV": "development", "JWT_SECRET_KEY": "<generate-a-random-64-char-secret>"})
    assert "<" not in settings.jwt_secret_key
