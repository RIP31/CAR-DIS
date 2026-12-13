"""Fixed-window rate limiting.

Production uses Redis (e.g. Upstash ``rediss://``) so limits are shared by
every serverless instance. The in-memory backend exists only for local
development and tests; production configuration refuses to start without
Redis (see ``app.core.settings``).

If Redis is unreachable the limiter *fails open* (the request is allowed and
an error is logged) so an outage of the limiter does not take the whole API
down. Monitor the ``rate_limit_backend_error`` log event.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable, Protocol

from fastapi import HTTPException, Request, status

from app.core.settings import Settings, get_settings

logger = logging.getLogger(__name__)

_LIMIT_RE = re.compile(r"^\s*(\d+)\s*/\s*(\d*)\s*(second|minute|hour|day)s?\s*$", re.IGNORECASE)
_UNIT_SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400}


@dataclass(frozen=True)
class Limit:
    count: int
    window_seconds: int

    @classmethod
    def parse(cls, text: str) -> "Limit":
        match = _LIMIT_RE.match(text)
        if not match:
            raise ValueError(f"Invalid rate limit {text!r}; expected e.g. '10/minute' or '5/15minute'")
        multiplier = int(match.group(2) or 1)
        return cls(int(match.group(1)), multiplier * _UNIT_SECONDS[match.group(3).lower()])


class Backend(Protocol):
    def hit(self, key: str, window_seconds: int) -> tuple[int, int]:
        """Increment ``key`` and return ``(count, seconds_until_reset)``."""


class MemoryBackend:
    """Process-local store. Development and tests only."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._windows: dict[str, tuple[int, float]] = {}

    def hit(self, key: str, window_seconds: int) -> tuple[int, int]:
        now = self._clock()
        with self._lock:
            count, reset_at = self._windows.get(key, (0, 0.0))
            if now >= reset_at:
                count, reset_at = 0, now + window_seconds
            count += 1
            self._windows[key] = (count, reset_at)
            if len(self._windows) > 50_000:  # bound memory
                self._windows = {k: v for k, v in self._windows.items() if v[1] > now}
        return count, max(1, math.ceil(reset_at - now))


class RedisBackend:
    def __init__(self, client) -> None:
        self._client = client

    @classmethod
    def from_url(cls, url: str) -> "RedisBackend":
        import redis

        return cls(redis.Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2, health_check_interval=30))

    def hit(self, key: str, window_seconds: int) -> tuple[int, int]:
        pipe = self._client.pipeline(transaction=True)
        pipe.incr(key)
        pipe.expire(key, window_seconds, nx=True)
        pipe.ttl(key)
        count, _, ttl = pipe.execute()
        return int(count), int(ttl) if ttl and ttl > 0 else window_seconds


class RateLimiter:
    def __init__(self, backend: Backend | None, *, enabled: bool = True, prefix: str = "cardis:rl") -> None:
        self.backend = backend
        self.enabled = enabled and backend is not None
        self.prefix = prefix

    def check(self, scope: str, identifier: str, limit: Limit) -> None:
        if not self.enabled:
            return
        digest = hashlib.sha256(identifier.encode("utf-8")).hexdigest()[:32]
        key = f"{self.prefix}:{scope}:{digest}"
        try:
            count, retry_after = self.backend.hit(key, limit.window_seconds)  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001 - fail open, but loudly
            logger.error("rate_limit_backend_error", extra={"scope": scope})
            return
        if count > limit.count:
            logger.warning("rate_limited", extra={"scope": scope})
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )


_limiter: RateLimiter | None = None
_limiter_lock = threading.Lock()


def build_limiter(settings: Settings) -> RateLimiter:
    if not settings.rate_limit_enabled:
        return RateLimiter(None, enabled=False)
    if settings.rate_limit_backend == "redis":
        return RateLimiter(RedisBackend.from_url(settings.redis_url))
    return RateLimiter(MemoryBackend())


def get_limiter() -> RateLimiter:
    global _limiter
    if _limiter is None:
        with _limiter_lock:
            if _limiter is None:
                _limiter = build_limiter(get_settings())
    return _limiter


def set_limiter(limiter: RateLimiter | None) -> None:
    """Replace the process limiter (used by tests)."""
    global _limiter
    _limiter = limiter


def client_ip(request: Request) -> str:
    settings = get_settings()
    if settings.trust_proxy_headers:
        # Vercel sets x-real-ip / x-forwarded-for to the real client address.
        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            return real_ip.strip()
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit(scope: str, setting_name: str) -> Callable[[Request], None]:
    """FastAPI dependency enforcing the per-IP limit configured in ``setting_name``."""

    def dependency(request: Request) -> None:
        limit = Limit.parse(getattr(get_settings(), setting_name))
        get_limiter().check(scope, client_ip(request), limit)

    return dependency


def check_identifier_limit(scope: str, identifier: str, setting_name: str) -> None:
    """Additional limit keyed on e.g. the target email (stops distributed brute force)."""
    limit = Limit.parse(getattr(get_settings(), setting_name))
    get_limiter().check(scope, identifier.strip().lower(), limit)
