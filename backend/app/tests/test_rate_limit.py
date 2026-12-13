import pytest
from fastapi.testclient import TestClient

from app.core.rate_limit import Limit, MemoryBackend, RateLimiter, RedisBackend, set_limiter
from app.tests.helpers import DEFAULT_PASSWORD


@pytest.fixture
def limiter():
    instance = RateLimiter(MemoryBackend())
    set_limiter(instance)
    yield instance
    set_limiter(None)


def test_limit_parsing() -> None:
    assert Limit.parse("10/minute") == Limit(10, 60)
    assert Limit.parse("5/15minute") == Limit(5, 900)
    assert Limit.parse("100 / hour") == Limit(100, 3600)
    with pytest.raises(ValueError):
        Limit.parse("lots")


def test_memory_window_resets() -> None:
    now = [1000.0]
    backend = MemoryBackend(clock=lambda: now[0])
    assert backend.hit("k", 60)[0] == 1
    assert backend.hit("k", 60)[0] == 2
    now[0] += 61
    assert backend.hit("k", 60)[0] == 1


class FakePipeline:
    def __init__(self, store):
        self.store, self.ops = store, []

    def incr(self, key):
        self.ops.append(("incr", key))

    def expire(self, key, seconds, nx=False):
        self.ops.append(("expire", key, seconds))

    def ttl(self, key):
        self.ops.append(("ttl", key))

    def execute(self):
        results = []
        for op in self.ops:
            if op[0] == "incr":
                self.store[op[1]] = self.store.get(op[1], 0) + 1
                results.append(self.store[op[1]])
            elif op[0] == "expire":
                results.append(True)
            else:
                results.append(42)
        return results


class FakeRedis:
    def __init__(self):
        self.store = {}

    def pipeline(self, transaction=True):
        return FakePipeline(self.store)


def test_redis_backend_counts_and_reports_ttl() -> None:
    backend = RedisBackend(FakeRedis())
    assert backend.hit("k", 60) == (1, 42)
    assert backend.hit("k", 60) == (2, 42)


def test_backend_failure_fails_open() -> None:
    class Broken:
        def hit(self, key, window):
            raise ConnectionError("redis down")

    RateLimiter(Broken()).check("login", "1.2.3.4", Limit(1, 60))  # does not raise


def test_login_is_rate_limited_per_ip(client: TestClient, limiter, monkeypatch) -> None:
    from app.core import settings as settings_module

    monkeypatch.setattr(settings_module.get_settings(), "rate_limit_login", "3/minute")
    for i in range(3):
        response = client.post("/api/auth/login", json={"email": f"u{i}@example.com", "password": "wrong-pass1"})
        assert response.status_code == 401
    blocked = client.post("/api/auth/login", json={"email": "u9@example.com", "password": "wrong-pass1"})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
    assert blocked.json()["code"] == "rate_limited"


def test_login_is_rate_limited_per_account(client: TestClient, limiter, monkeypatch) -> None:
    from app.core import settings as settings_module

    monkeypatch.setattr(settings_module.get_settings(), "rate_limit_login", "2/minute")
    monkeypatch.setattr(settings_module.get_settings(), "trust_proxy_headers", True)
    codes = [
        client.post(
            "/api/auth/login",
            headers={"X-Real-IP": f"10.0.0.{i}"},
            json={"email": "victim@example.com", "password": "guess-123"},
        ).status_code
        for i in range(3)
    ]
    assert codes == [401, 401, 429]


def test_register_is_rate_limited(client: TestClient, limiter, monkeypatch) -> None:
    from app.core import settings as settings_module

    monkeypatch.setattr(settings_module.get_settings(), "rate_limit_register", "2/minute")
    codes = [
        client.post(
            "/api/auth/register",
            json={"name": "N", "email": f"r{i}@example.com", "password": DEFAULT_PASSWORD},
        ).status_code
        for i in range(3)
    ]
    assert codes == [201, 201, 429]


def test_callback_form_is_rate_limited(client: TestClient, limiter, monkeypatch) -> None:
    from app.core import settings as settings_module

    monkeypatch.setattr(settings_module.get_settings(), "rate_limit_callback", "1/minute")
    payload = {"name": "N", "phone": "+1 555 0100", "preferred_time": "AM"}
    assert client.post("/api/callbacks", json=payload).status_code == 201
    assert client.post("/api/callbacks", json=payload).status_code == 429


def test_proxy_headers_ignored_unless_trusted(client: TestClient, limiter, monkeypatch) -> None:
    from app.core import settings as settings_module

    monkeypatch.setattr(settings_module.get_settings(), "rate_limit_callback", "1/minute")
    monkeypatch.setattr(settings_module.get_settings(), "trust_proxy_headers", False)
    payload = {"name": "N", "phone": "+1 555 0100", "preferred_time": "AM"}
    assert client.post("/api/callbacks", json=payload, headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 201
    # Spoofing a different forwarded address must not reset the limit.
    assert client.post("/api/callbacks", json=payload, headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 429
