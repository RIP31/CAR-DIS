import base64

from fastapi.testclient import TestClient

from app.core.settings import build_settings


def test_api_security_headers(client: TestClient) -> None:
    response = client.get("/api/health")
    headers = response.headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in headers["Permissions-Policy"]
    assert headers["Cache-Control"] == "no-store"
    assert headers["X-Request-ID"]
    assert "Strict-Transport-Security" not in headers  # only in production


def test_request_id_is_propagated(client: TestClient) -> None:
    assert client.get("/api/health", headers={"X-Request-ID": "abc-123"}).headers["X-Request-ID"] == "abc-123"
    weird = client.get("/api/health", headers={"X-Request-ID": "<script>"}).headers["X-Request-ID"]
    assert weird != "<script>"


def test_public_catalogue_is_cacheable(client: TestClient) -> None:
    assert "no-store" not in client.get("/api/vehicles").headers.get("Cache-Control", "")


def test_docs_available_outside_production(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def _production_app():
    from app.main import create_app

    settings = build_settings(
        {
            "APP_ENV": "production",
            "DATABASE_URL": "postgresql://u:p@db.example.com:6543/postgres",
            "JWT_SECRET_KEY": "p" * 64,
            "PII_ENCRYPTION_KEY": base64.urlsafe_b64encode(b"z" * 32).decode(),
            "REDIS_URL": "rediss://default:x@example.upstash.io:6379",
            "EMAIL_PROVIDER": "resend",
            "RESEND_API_KEY": "re_x",
            "FRONTEND_BASE_URL": "https://cardis.example.com",
            "CORS_ORIGINS": "https://cardis.example.com",
        }
    )
    return create_app(settings)


def test_docs_disabled_in_production() -> None:
    with TestClient(_production_app()) as prod:
        assert prod.get("/docs").status_code == 404
        assert prod.get("/redoc").status_code == 404
        assert prod.get("/openapi.json").status_code == 404


def test_hsts_in_production() -> None:
    with TestClient(_production_app()) as prod:
        assert "max-age=" in prod.get("/api/health").headers["Strict-Transport-Security"]


def test_cors_rejects_unknown_origin(client: TestClient) -> None:
    response = client.options(
        "/api/vehicles",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert response.headers.get("access-control-allow-origin") is None
