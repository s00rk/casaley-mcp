"""HTTP layer: rate limiting, retries with backoff, ETag cache, challenge detection. Thread-safe.

The MCP SDK runs synchronous tools in a worker-thread pool, so one `HttpClient` may serve several tool calls at
once. Everything mutable here is guarded by a lock, and identical concurrent requests are collapsed.
"""

from __future__ import annotations

import json
import random
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from .cache import Cache
from .config import Config
from .errors import ChallengeBlockedError, UpstreamHTTPError

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
CHALLENGE_PAUSE_SECONDS = 300
RATE_PENALTY_SECONDS = 300
MAX_RETRY_AFTER_SECONDS = 60
_KEY_LOCK_STRIPES = 64

Clock = Callable[[], float]
Sleep = Callable[[float], None]


class SlotStore(Protocol):
    def reserve_slot(self, name: str, now: float, interval: float, max_ahead: float = ...) -> float | None: ...


class RateLimiter:
    """Spaces requests `1 / rps` seconds apart, across threads AND processes.

    Send slots are reserved in `slots` (the shared SQLite cache), so two server processes using the same cache
    directory share one schedule and their combined rate stays at `rps`. If the store is unavailable it falls back
    to a per-process schedule. After a 429 the rate is halved for `RATE_PENALTY_SECONDS`.
    """

    def __init__(
        self,
        rps: float,
        clock: Clock,
        sleep: Sleep,
        slots: SlotStore | None = None,
        name: str = "casaley",
    ):
        if rps <= 0:
            raise ValueError("rps must be positive")
        self.base_rps = rps
        self._clock = clock
        self._sleep = sleep
        self._slots = slots
        self._name = name
        self._lock = threading.Lock()
        self._next_local_slot = 0.0
        self._penalized_until = 0.0

    @property
    def rps(self) -> float:
        with self._lock:
            penalized = self._clock() < self._penalized_until
        return self.base_rps / 2 if penalized else self.base_rps

    def penalize(self, seconds: float = RATE_PENALTY_SECONDS) -> None:
        with self._lock:
            self._penalized_until = max(self._penalized_until, self._clock() + seconds)

    def acquire(self) -> float:
        """Blocks until this caller's slot arrives. Returns the time waited, in seconds."""
        interval = 1.0 / self.rps
        now = self._clock()
        slot = self._slots.reserve_slot(self._name, now, interval) if self._slots else None
        if slot is None:
            with self._lock:
                slot = max(now, self._next_local_slot)
                self._next_local_slot = slot + interval
        wait = slot - now
        if wait > 0:
            self._sleep(wait)
        return max(0.0, wait)


@dataclass
class RequestTally:
    """Number of HTTP requests sent by the current thread while the tally was active."""

    count: int = 0


class HttpClient:
    def __init__(
        self,
        config: Config,
        cache: Cache,
        transport: httpx.BaseTransport | None = None,
        sleep: Sleep = time.sleep,
        clock: Clock = time.time,
    ):
        self.config = config
        self.cache = cache
        self._sleep = sleep
        self._clock = clock
        self.rate_limiter = RateLimiter(config.rps, clock, sleep, slots=cache)
        # httpx.Client is thread-safe: its connection pool may be shared by worker threads.
        self._client = httpx.Client(
            timeout=config.timeout,
            headers={"User-Agent": config.user_agent, "Accept": "application/json"},
            transport=transport,
            follow_redirects=True,
        )
        self._state_lock = threading.Lock()
        self._requests_sent = 0
        self._blocked_until = 0.0
        self._thread_state = threading.local()
        self._key_locks = [threading.RLock() for _ in range(_KEY_LOCK_STRIPES)]

    def close(self) -> None:
        self._client.close()

    # ---------------------------------------------------------------- accounting

    @property
    def requests_sent(self) -> int:
        """Total requests sent by this client (all threads)."""
        with self._state_lock:
            return self._requests_sent

    @contextmanager
    def tally(self) -> Iterator[RequestTally]:
        """Counts the requests sent by the current thread inside the block (exact even under concurrency)."""
        tally = RequestTally()
        active: list[RequestTally] = self._thread_state.__dict__.setdefault("tallies", [])
        active.append(tally)
        try:
            yield tally
        finally:
            active.remove(tally)

    def _record_request(self) -> None:
        with self._state_lock:
            self._requests_sent += 1
        for tally in getattr(self._thread_state, "tallies", ()):
            tally.count += 1

    # ---------------------------------------------------------------- challenge pause

    def _block(self, url: str) -> None:
        """On a challenge nothing is retried: ALL requests pause for `CHALLENGE_PAUSE_SECONDS`."""
        with self._state_lock:
            self._blocked_until = self._clock() + CHALLENGE_PAUSE_SECONDS
        raise ChallengeBlockedError(
            f"{url} respondió HTML en lugar de JSON (posible desafío de Cloudflare). "
            f"casaley-mcp no evade desafíos: se pausan las consultas {CHALLENGE_PAUSE_SECONDS // 60} minutos."
        )

    def _raise_if_blocked(self) -> None:
        with self._state_lock:
            remaining = self._blocked_until - self._clock()
        if remaining > 0:
            raise ChallengeBlockedError(
                f"Consultas en pausa por un desafío previo de Cloudflare; reintenta en {remaining:.0f} s."
            )

    # ---------------------------------------------------------------- sending

    def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            self._raise_if_blocked()
            self.rate_limiter.acquire()
            self._record_request()
            try:
                response = self._client.request(method, url, **kwargs)
            except httpx.TransportError as exc:
                last_error = exc
            else:
                if response.status_code not in RETRYABLE_STATUS:
                    return response
                last_error = UpstreamHTTPError(response.status_code, url)
                if response.status_code == 429:
                    self.rate_limiter.penalize()
                retry_after = _retry_after_seconds(response)
                if retry_after is not None and attempt < self.config.max_retries:
                    self._sleep(min(retry_after, MAX_RETRY_AFTER_SECONDS))
                    continue
            if attempt < self.config.max_retries:
                self._sleep(2**attempt * random.uniform(0.75, 1.25))
        if isinstance(last_error, UpstreamHTTPError):
            raise last_error
        raise UpstreamHTTPError(0, url, f"error de red: {last_error}") from last_error

    @contextmanager
    def _single_flight(self, cache_key: str | None) -> Iterator[None]:
        """Serializes requests that share a cache key, so concurrent identical calls hit the network once."""
        if cache_key is None:
            yield
            return
        with self._key_locks[hash(cache_key) % _KEY_LOCK_STRIPES]:
            yield

    def get_json(
        self,
        method: str,
        url: str,
        *,
        body: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        cache_key: str | None = None,
        ttl: float = 0,
    ) -> tuple[Any, bool]:
        """Returns `(data, from_cache)`. An expired entry with an ETag is revalidated with If-None-Match."""
        with self._single_flight(cache_key):
            cached = self.cache.get(cache_key) if cache_key else None
            if cached and time.time() - cached.saved_at < ttl:
                return cached.value, True
            request_headers = dict(headers or {})
            if cached and cached.etag:
                request_headers["If-None-Match"] = cached.etag
            kwargs: dict[str, Any] = {"headers": request_headers}
            if body is not None:
                kwargs["json"] = body
            if params:
                kwargs["params"] = params
            response = self._send(method, url, **kwargs)
            if response.status_code == 304 and cached and cache_key:
                self.cache.touch(cache_key)
                return cached.value, True
            if "text/html" in response.headers.get("content-type", ""):
                self._block(url)
            if response.status_code >= 400:
                raise UpstreamHTTPError(response.status_code, url, response.text[:200])
            try:
                data = response.json()
            except json.JSONDecodeError as exc:
                raise UpstreamHTTPError(response.status_code, url, "la respuesta no es JSON") from exc
            if cache_key:
                self.cache.set(cache_key, data, response.headers.get("etag"))
            return data, False

    def get_text(self, url: str, *, cache_key: str | None = None, ttl: float = 0) -> str:
        with self._single_flight(cache_key):
            cached = self.cache.get(cache_key) if cache_key else None
            if cached and time.time() - cached.saved_at < ttl:
                return str(cached.value)
            request_headers = {"Accept": "text/html,application/javascript,*/*"}
            if cached and cached.etag:
                request_headers["If-None-Match"] = cached.etag
            response = self._send("GET", url, headers=request_headers)
            if response.status_code == 304 and cached and cache_key:
                self.cache.touch(cache_key)
                return str(cached.value)
            if response.status_code in (403, 503) and _looks_like_challenge(response):
                self._block(url)
            if response.status_code >= 400:
                raise UpstreamHTTPError(response.status_code, url)
            if cache_key:
                self.cache.set(cache_key, response.text, response.headers.get("etag"))
            return response.text


def _looks_like_challenge(response: httpx.Response) -> bool:
    if "text/html" not in response.headers.get("content-type", ""):
        return False
    text = response.text
    return "challenge" in text or "Just a moment" in text or "cf-chl" in text


def _retry_after_seconds(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None
