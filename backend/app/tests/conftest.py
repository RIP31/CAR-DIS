import base64
import os
import tempfile

# Configure the test environment before any application module is imported.
_TEST_DB_DIR = tempfile.mkdtemp(prefix="cardis-tests-")
os.environ["APP_ENV"] = "test"
os.environ["APP_DEBUG"] = "false"
os.environ.setdefault("DATABASE_URL", f"sqlite+pysqlite:///{_TEST_DB_DIR}/test.db".replace("\\", "/"))
os.environ["JWT_SECRET_KEY"] = "test-only-secret-key-that-is-long-enough-123456"
os.environ["PII_ENCRYPTION_KEY"] = base64.urlsafe_b64encode(b"t" * 32).decode()
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["RATE_LIMIT_BACKEND"] = "memory"
os.environ.pop("REDIS_URL", None)
os.environ["EMAIL_PROVIDER"] = "outbox"
os.environ.pop("RESEND_API_KEY", None)
os.environ["REQUIRE_EMAIL_VERIFICATION"] = "false"
os.environ["AUTO_CREATE_SCHEMA"] = "false"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.database import Base, engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.helpers import register_and_login  # noqa: E402
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@pytest.fixture(autouse=True)
def _clean_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture
def db_session():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        except Exception:
            db_session.rollback()
            raise

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def admin_token(client, db_session) -> str:
    return register_and_login(client, db_session, email="root-admin@example.com", role="ADMIN")


@pytest.fixture
def user_token(client, db_session) -> str:
    return register_and_login(client, db_session, email="customer@example.com", role="USER")
