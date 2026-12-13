import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth import admin_router as admin_users_router
from app.api.auth import router as auth_router
from app.api.callbacks import router as callbacks_router
from app.api.notifications import router as notifications_router
from app.api.purchases import router as purchases_router
from app.api.vehicles import router as vehicles_router
from app.api.wishlist import router as wishlist_router
from app.core.database import Base, engine
from app.core.dependencies import CSRF_HEADER
from app.core.exceptions import register_exception_handlers
from app.core.logging_config import configure_logging
from app.core.middleware import SecurityHeadersMiddleware
from app.core.settings import Settings, get_settings

logger = logging.getLogger("app")


def _init_sentry(settings: Settings) -> None:
    if not settings.sentry_dsn:
        return
    try:
        import sentry_sdk

        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.app_env,
            send_default_pii=False,  # never ship request bodies/cookies/user data
            traces_sample_rate=0.0,
        )
    except ImportError:  # pragma: no cover - optional dependency
        logger.warning("SENTRY_DSN is set but sentry-sdk is not installed")


def create_app(settings: Settings) -> FastAPI:
    configure_logging(settings.log_level, settings.log_json)
    _init_sentry(settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # Production schema is managed exclusively by Alembic migrations.
        if settings.auto_create_schema and not settings.is_production:
            import app.models  # noqa: F401

            Base.metadata.create_all(bind=engine)
            logger.warning("AUTO_CREATE_SCHEMA=true: tables created with create_all (development only)")
        logger.info("startup", extra={"env": settings.app_env, "docs": settings.docs_enabled})
        yield
        engine.dispose()

    application = FastAPI(
        title=settings.app_name,
        debug=settings.app_debug,
        lifespan=lifespan,
        # Interactive API docs are disabled in production unless DOCS_ENABLED=true.
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", CSRF_HEADER, "X-Request-ID"],
        expose_headers=["X-Total-Count", "X-Limit", "X-Offset", "X-Request-ID", "Retry-After"],
        max_age=600,
    )
    # Added last so it wraps everything (including CORS and error responses).
    application.add_middleware(SecurityHeadersMiddleware, hsts=settings.is_production)

    register_exception_handlers(application)

    application.include_router(auth_router)
    application.include_router(admin_users_router)
    application.include_router(vehicles_router)
    application.include_router(purchases_router)
    application.include_router(wishlist_router)
    application.include_router(callbacks_router)
    application.include_router(notifications_router)


    @application.get("/")
    def root() -> dict[str, str]:
        return {"message": "Car Dealership Inventory System API"}


    @application.get("/health")
    @application.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "healthy"}

    return application


app = create_app(get_settings())
