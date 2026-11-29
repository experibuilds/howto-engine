"""Shared HTTP client, retries with backoff, and a small per-dependency circuit breaker."""
from __future__ import annotations

import asyncio
import logging
import random
import time
from typing import Any, Awaitable, Callable, TypeVar

import httpx

log = logging.getLogger("howto")
T = TypeVar("T")

USER_AGENT = "howto-engine/1.0 (+https://github.com/experibuilds/howto-engine)"
_client: httpx.AsyncClient | None = None


def client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(20.0, connect=5.0),
            headers={"User-Agent": USER_AGENT},
            limits=httpx.Limits(max_connections=50, max_keepalive_connections=20),
        )
    return _client


async def close_client() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


class UpstreamError(Exception):
    """A dependency failed; message is safe to log, never shown raw to users."""

    def __init__(self, dependency: str, message: str, status: int | None = None, retryable: bool = True):
        super().__init__(f"{dependency}: {message}")
        self.dependency = dependency
        self.status = status
        self.retryable = retryable


class CircuitBreaker:
    """Opens after `threshold` consecutive failures; half-opens after `cooldown` seconds."""

    def __init__(self, threshold: int = 3, cooldown: float = 60.0):
        self.threshold = threshold
        self.cooldown = cooldown
        self.failures = 0
        self.opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        if self.opened_at is None:
            return False
        if time.monotonic() - self.opened_at >= self.cooldown:
            return False  # half-open: allow one try
        return True

    def success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_at = time.monotonic()


_breakers: dict[str, CircuitBreaker] = {}


def breaker(name: str) -> CircuitBreaker:
    if name not in _breakers:
        _breakers[name] = CircuitBreaker()
    return _breakers[name]


def breaker_states() -> dict[str, str]:
    return {k: ("open" if b.is_open else "closed") for k, b in _breakers.items()}


async def guarded(
    name: str,
    fn: Callable[[], Awaitable[T]],
    *,
    retries: int = 1,
    timeout: float = 20.0,
) -> T:
    """Run fn behind the circuit breaker named `name`, with timeout and jittered retries."""
    b = breaker(name)
    if b.is_open:
        raise UpstreamError(name, "circuit open")
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            result = await asyncio.wait_for(fn(), timeout=timeout)
            b.success()
            return result
        except UpstreamError as e:
            last = e
            if not e.retryable:
                break
        except (httpx.HTTPError, asyncio.TimeoutError, ValueError, KeyError) as e:
            last = UpstreamError(name, f"{type(e).__name__}: {str(e)[:200]}")
        if attempt < retries:
            await asyncio.sleep(0.4 * (2**attempt) + random.random() * 0.2)
    if not (isinstance(last, UpstreamError) and last.status in (413, 429)):
        b.failure()  # rate limits are expected on free tiers; don't trip the breaker for them
    log.warning("dependency_failed", extra={"dependency": name, "error": str(last)[:300]})
    raise last if isinstance(last, UpstreamError) else UpstreamError(name, str(last))


def raise_for_status(dep: str, r: httpx.Response) -> None:
    if r.status_code >= 400:
        retryable = r.status_code in (408, 409, 425, 429) or r.status_code >= 500
        raise UpstreamError(dep, f"HTTP {r.status_code}: {r.text[:200]}", r.status_code, retryable)


def jitter_sleep_ms(ms: int) -> Awaitable[Any]:
    return asyncio.sleep(ms / 1000)
