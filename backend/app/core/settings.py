"""Application configuration.

Configuration is read from environment variables (optionally via a local
``.env`` file for development). Three environments are supported:

* ``development`` – convenient local defaults, never safe for the internet.
* ``test``        – used by the automated test-suite.
* ``production``  – strict: the process refuses to start when a mandatory
  secret is missing, weak, or a known placeholder.

When running on Vercel (``VERCEL=1``) the environment defaults to
``production`` and ``development`` is refused, so a deployment can never
silently run with development security settings.
"""

from __future__ import annotations

import base64
import logging
import os
import secrets
from functools import lru_cache
from typing import Literal, Mapping

from dotenv import load_dotenv
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

Environment = Literal["development", "test", "production"]

# Values that must never be accepted as a JWT secret in production.
KNOWN_PLACEHOLDER_SECRETS = {
    "change-me",
    "changeme",
    "secret",
    "super-secret-key-for-local-dev",
    "your-secret-key",
    "replace-me",
    "replace-with-a-long-random-secret",
}
MIN_JWT_SECRET_LENGTH = 32


def _is_placeholder_secret(value: str) -> bool:
    """Known sample values, or template markers such as ``<generate-...>``."""
    lowered = value.strip().lower()
    return lowered in KNOWN_PLACEHOLDER_SECRETS or ("<" in lowered and ">" in lowered)


class ConfigurationError(RuntimeError):
    """Raised when the configuration is unsafe or incomplete."""


class Settings(BaseModel):
    app_name: str = "Car Dealership Inventory System API"
    app_env: Environment = "development"
    app_debug: bool = False

    # Database
    database_url: str = "sqlite+pysqlite:///./car_dealership.db"
    # "null" = open/close a connection per request (serverless + Supabase pooler)
    # "queue" = classic in-process connection pool (long-running servers)
    db_pool_mode: Literal["null", "queue"] = "queue"
    db_connect_timeout: int = 10
    db_statement_timeout_ms: int = 15000

    # Auth
    jwt_secret_key: str = Field(default="", repr=False)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_domain: str | None = None

    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )

    # PII encryption (AES-256-GCM). Base64 (urlsafe or standard) encoded 32-byte keys.
    pii_encryption_key: str = Field(default="", repr=False)
    pii_encryption_old_keys: list[str] = Field(default_factory=list, repr=False)

    # API documentation
    docs_enabled: bool = True

    # Rate limiting
    rate_limit_enabled: bool = True
    rate_limit_backend: Literal["memory", "redis"] = "memory"
    redis_url: str = Field(default="", repr=False)
    rate_limit_login: str = "10/minute"
    rate_limit_register: str = "5/minute"
    rate_limit_password_reset: str = "5/15minute"
    rate_limit_callback: str = "5/minute"
    trust_proxy_headers: bool = False

    # Email (password reset / verification)
    email_provider: Literal["outbox", "resend"] = "outbox"
    resend_api_key: str = Field(default="", repr=False)
    email_from: str = "CAR-DIS <no-reply@localhost>"
    frontend_base_url: str = "http://localhost:3000"
    require_email_verification: bool = False
    password_reset_token_minutes: int = 30
    email_verification_token_hours: int = 48

    # Supabase Storage (vehicle images)
    supabase_url: str = ""
    supabase_service_role_key: str = Field(default="", repr=False)
    supabase_storage_bucket: str = "vehicle-images"
    max_image_bytes: int = 4 * 1024 * 1024  # Vercel request bodies are capped at 4.5 MB

    # Observability
    log_level: str = "INFO"
    log_json: bool = False
    sentry_dsn: str = Field(default="", repr=False)

    # Schema management. Production must use Alembic migrations.
    auto_create_schema: bool = False

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _list(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def normalize_database_url(url: str) -> str:
    """Use the psycopg (v3) driver for any PostgreSQL URL."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def decode_key(raw: str) -> bytes:
    """Decode a base64 encoded 32 byte AES key."""
    padded = raw.strip() + "=" * (-len(raw.strip()) % 4)
    for decoder in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            key = decoder(padded)
        except Exception:  # noqa: BLE001 - try the next alphabet
            continue
        if len(key) == 32:
            return key
    raise ConfigurationError(
        "PII_ENCRYPTION_KEY must be a base64 encoded 32-byte key. Generate one with: "
        "python -c \"import secrets,base64;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())\""
    )


def _resolve_environment(env: Mapping[str, str]) -> Environment:
    on_vercel = env.get("VERCEL") == "1"
    raw = (env.get("APP_ENV") or "").strip().lower()
    if not raw:
        return "production" if on_vercel else "development"
    if raw in {"prod", "production"}:
        return "production"
    if raw in {"test", "testing"}:
        return "test"
    if raw in {"dev", "development", "local"}:
        if on_vercel:
            raise ConfigurationError(
                "APP_ENV=development is not allowed on Vercel. Set APP_ENV=production."
            )
        return "development"
    raise ConfigurationError(f"Unknown APP_ENV value: {raw!r}")


def build_settings(env: Mapping[str, str]) -> Settings:
    """Build and validate settings from a mapping of environment variables."""
    app_env = _resolve_environment(env)
    production = app_env == "production"
    errors: list[str] = []

    # --- Debug -----------------------------------------------------------
    app_debug = _bool(env.get("APP_DEBUG"), default=False)
    if production and app_debug:
        errors.append("APP_DEBUG must be false in production.")

    # --- Database ----------------------------------------------------------
    database_url = env.get("DATABASE_URL", "").strip()
    if not database_url:
        if production:
            errors.append("DATABASE_URL is required in production.")
        database_url = "sqlite+pysqlite:///./car_dealership.db"
    database_url = normalize_database_url(database_url)
    if production and database_url.startswith("sqlite"):
        errors.append("SQLite is not supported in production; use PostgreSQL.")

    on_vercel = env.get("VERCEL") == "1"
    default_pool = "null" if (on_vercel or production) else "queue"
    db_pool_mode = (env.get("DB_POOL_MODE") or default_pool).strip().lower()
    if db_pool_mode not in {"null", "queue"}:
        errors.append("DB_POOL_MODE must be 'null' or 'queue'.")
        db_pool_mode = default_pool

    # --- JWT -------------------------------------------------------------
    jwt_secret = env.get("JWT_SECRET_KEY", "").strip()
    if production:
        if not jwt_secret:
            errors.append("JWT_SECRET_KEY is required in production.")
        elif _is_placeholder_secret(jwt_secret):
            errors.append("JWT_SECRET_KEY is a placeholder value; generate a random secret.")
        elif len(jwt_secret) < MIN_JWT_SECRET_LENGTH:
            errors.append(
                f"JWT_SECRET_KEY must be at least {MIN_JWT_SECRET_LENGTH} characters."
            )
    elif not jwt_secret or _is_placeholder_secret(jwt_secret):
        # Development/test: never fall back to a predictable secret.
        jwt_secret = secrets.token_urlsafe(48)
        if app_env == "development":
            logger.warning(
                "JWT_SECRET_KEY not set; using an ephemeral random secret. "
                "Sessions will not survive a restart."
            )
    jwt_algorithm = env.get("JWT_ALGORITHM", "HS256").strip()
    if jwt_algorithm not in {"HS256", "HS384", "HS512"}:
        errors.append("JWT_ALGORITHM must be one of HS256, HS384, HS512.")

    # --- PII encryption key ------------------------------------------------
    pii_key = env.get("PII_ENCRYPTION_KEY", "").strip()
    old_keys = _list(env.get("PII_ENCRYPTION_OLD_KEYS"))
    if pii_key:
        try:
            decode_key(pii_key)
            for old in old_keys:
                decode_key(old)
        except ConfigurationError as exc:
            errors.append(str(exc))
    elif production:
        errors.append("PII_ENCRYPTION_KEY is required in production.")
    else:
        pii_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
        if app_env == "development":
            logger.warning(
                "PII_ENCRYPTION_KEY not set; using an ephemeral key. Encrypted "
                "customer fields written now will be unreadable after a restart."
            )

    # --- CORS ------------------------------------------------------------
    cors_origins = _list(env.get("CORS_ORIGINS")) or (
        [] if production else ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    if "*" in cors_origins:
        errors.append("CORS_ORIGINS must not contain '*' (credentials are enabled).")

    # --- Rate limiting -----------------------------------------------------
    rate_limit_enabled = _bool(env.get("RATE_LIMIT_ENABLED"), default=app_env != "test")
    redis_url = env.get("REDIS_URL", "").strip()
    backend = (env.get("RATE_LIMIT_BACKEND") or ("redis" if redis_url else "memory")).strip().lower()
    if backend not in {"memory", "redis"}:
        errors.append("RATE_LIMIT_BACKEND must be 'memory' or 'redis'.")
        backend = "memory"
    if backend == "redis" and not redis_url:
        errors.append("REDIS_URL is required when RATE_LIMIT_BACKEND=redis.")
    if production and rate_limit_enabled and backend != "redis":
        errors.append(
            "Production rate limiting requires a shared Redis store (set REDIS_URL, "
            "e.g. an Upstash Redis rediss:// URL). In-memory limits do not work on serverless."
        )

    # --- Email -------------------------------------------------------------
    email_provider = (env.get("EMAIL_PROVIDER") or ("resend" if env.get("RESEND_API_KEY") else "outbox")).strip().lower()
    if email_provider not in {"outbox", "resend"}:
        errors.append("EMAIL_PROVIDER must be 'outbox' or 'resend'.")
        email_provider = "outbox"
    if email_provider == "resend" and not env.get("RESEND_API_KEY"):
        errors.append("RESEND_API_KEY is required when EMAIL_PROVIDER=resend.")
    if production and email_provider == "outbox":
        errors.append(
            "Production requires a real email provider (EMAIL_PROVIDER=resend and RESEND_API_KEY)."
        )
    frontend_base_url = (env.get("FRONTEND_BASE_URL") or "").strip().rstrip("/")
    if not frontend_base_url:
        if production:
            errors.append("FRONTEND_BASE_URL is required in production (used in email links).")
        frontend_base_url = "http://localhost:3000"
    if production and not frontend_base_url.startswith("https://"):
        errors.append("FRONTEND_BASE_URL must use https:// in production.")

    cookie_samesite = (env.get("COOKIE_SAMESITE") or "lax").strip().lower()
    if cookie_samesite not in {"lax", "strict", "none"}:
        errors.append("COOKIE_SAMESITE must be lax, strict or none.")
        cookie_samesite = "lax"
    cookie_secure = _bool(env.get("COOKIE_SECURE"), default=production)
    if production and not cookie_secure:
        errors.append("COOKIE_SECURE must be true in production.")

    auto_create_schema = _bool(env.get("AUTO_CREATE_SCHEMA"), default=False)
    if production and auto_create_schema:
        errors.append("AUTO_CREATE_SCHEMA must be false in production; use Alembic migrations.")

    if errors:
        raise ConfigurationError(
            "Invalid configuration for APP_ENV="
            + app_env
            + ":\n  - "
            + "\n  - ".join(errors)
        )

    return Settings(
        app_name=env.get("APP_NAME", "Car Dealership Inventory System API"),
        app_env=app_env,
        app_debug=app_debug,
        database_url=database_url,
        db_pool_mode=db_pool_mode,  # type: ignore[arg-type]
        db_connect_timeout=int(env.get("DB_CONNECT_TIMEOUT", "10")),
        db_statement_timeout_ms=int(env.get("DB_STATEMENT_TIMEOUT_MS", "15000")),
        jwt_secret_key=jwt_secret,
        jwt_algorithm=jwt_algorithm,
        access_token_expire_minutes=int(env.get("ACCESS_TOKEN_EXPIRE_MINUTES", "30")),
        cookie_secure=cookie_secure,
        cookie_samesite=cookie_samesite,  # type: ignore[arg-type]
        cookie_domain=(env.get("COOKIE_DOMAIN") or None),
        cors_origins=cors_origins,
        pii_encryption_key=pii_key,
        pii_encryption_old_keys=old_keys,
        docs_enabled=_bool(env.get("DOCS_ENABLED"), default=not production),
        rate_limit_enabled=rate_limit_enabled,
        rate_limit_backend=backend,  # type: ignore[arg-type]
        redis_url=redis_url,
        rate_limit_login=env.get("RATE_LIMIT_LOGIN", "10/minute"),
        rate_limit_register=env.get("RATE_LIMIT_REGISTER", "5/minute"),
        rate_limit_password_reset=env.get("RATE_LIMIT_PASSWORD_RESET", "5/15minute"),
        rate_limit_callback=env.get("RATE_LIMIT_CALLBACK", "5/minute"),
        trust_proxy_headers=_bool(env.get("TRUST_PROXY_HEADERS"), default=on_vercel),
        email_provider=email_provider,  # type: ignore[arg-type]
        resend_api_key=env.get("RESEND_API_KEY", ""),
        email_from=env.get("EMAIL_FROM", "CAR-DIS <no-reply@localhost>"),
        frontend_base_url=frontend_base_url,
        require_email_verification=_bool(
            env.get("REQUIRE_EMAIL_VERIFICATION"), default=production
        ),
        password_reset_token_minutes=int(env.get("PASSWORD_RESET_TOKEN_MINUTES", "30")),
        email_verification_token_hours=int(env.get("EMAIL_VERIFICATION_TOKEN_HOURS", "48")),
        supabase_url=env.get("SUPABASE_URL", "").rstrip("/"),
        supabase_service_role_key=env.get("SUPABASE_SERVICE_ROLE_KEY", ""),
        supabase_storage_bucket=env.get("SUPABASE_STORAGE_BUCKET", "vehicle-images"),
        max_image_bytes=int(env.get("MAX_IMAGE_BYTES", str(4 * 1024 * 1024))),
        log_level=env.get("LOG_LEVEL", "INFO").upper(),
        log_json=_bool(env.get("LOG_JSON"), default=production),
        sentry_dsn=env.get("SENTRY_DSN", ""),
        auto_create_schema=auto_create_schema,
    )


@lru_cache
def get_settings() -> Settings:
    # A local .env file is a development convenience only; it never overrides
    # variables that are already set in the real environment.
    load_dotenv(override=False)
    return build_settings(os.environ)
