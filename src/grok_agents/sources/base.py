# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Sources: reads only, cached, rate limited.

There is no write path in this package and there is not going to be one. The
HTTP client exposes `get` and nothing else; the verbs that could change state
are defined only to raise, so an accidental `source.post(...)` fails loudly at
the call site instead of quietly working one day.

Credentials: read-only API keys, taken from environment variables by name,
never written to disk, never logged, never passed into a payload.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import httpx

from ..log import log_event

DEFAULT_CACHE_DIR = Path(os.environ.get("DESK_CACHE_DIR", ".cache"))
DEFAULT_TTL_SECONDS = 300.0


@runtime_checkable
class Source(Protocol):
    """A read-only source of public data."""

    name: str

    def get(self, path: str, params: Mapping[str, Any] | None = None) -> Any: ...


class WriteAttempted(RuntimeError):
    """Something tried to send state to a source. This desk only reads."""


class RateLimiter:
    """A minimum interval between calls. Deliberately boring."""

    def __init__(
        self,
        rps: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if rps <= 0:
            raise ValueError(f"rps must be positive, got {rps!r}")
        self.min_interval = 1.0 / rps
        self._sleep = sleep
        self._clock = clock
        self._last: float | None = None

    def acquire(self) -> float:
        now = self._clock()
        waited = 0.0
        if self._last is not None:
            waited = self.min_interval - (now - self._last)
            if waited > 0:
                self._sleep(waited)
                now = self._clock()
            else:
                waited = 0.0
        self._last = now
        return waited


class DiskCache:
    """A dumb JSON cache on disk. Keyed by url+params, expired by its own stamp."""

    def __init__(
        self,
        directory: str | Path = DEFAULT_CACHE_DIR,
        ttl: float = DEFAULT_TTL_SECONDS,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.directory = Path(directory)
        self.ttl = ttl
        self._clock = clock

    @staticmethod
    def key(url: str, params: Mapping[str, Any] | None) -> str:
        blob = json.dumps([url, sorted((params or {}).items())], default=str)
        return hashlib.sha256(blob.encode()).hexdigest()[:32]

    def _path(self, key: str) -> Path:
        return self.directory / f"{key}.json"

    def get(self, key: str) -> Any | None:
        path = self._path(key)
        if not path.exists():
            return None
        try:
            entry = json.loads(path.read_text())
            written_at = float(entry["ts"])
            value = entry["value"]
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            return None  # a half-written or foreign file is simply a miss
        if self._clock() - written_at > self.ttl:
            return None
        return value

    def set(self, key: str, value: Any) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        entry = {"ts": self._clock(), "value": value}
        self._path(key).write_text(json.dumps(entry, default=str))


class ReadOnlyHTTPSource:
    """GET-only HTTP with a cache and a rate limit.

    Subclass it and add domain methods that call `self.get(...)`; see
    `chain.ChainSource` and `market.MarketSource`.
    """

    def __init__(
        self,
        name: str,
        base_url: str,
        api_key_env: str | None = None,
        rps: float = 2.0,
        cache: DiskCache | None = None,
        client: httpx.Client | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.api_key_env = api_key_env
        self.rate_limiter = RateLimiter(rps)
        self.cache = cache if cache is not None else DiskCache()
        self._client = client
        self._timeout = timeout

    # -- the only verb --------------------------------------------------

    def get(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        url = f"{self.base_url}/{path.lstrip('/')}"
        key = DiskCache.key(url, params)
        cached = self.cache.get(key)
        if cached is not None:
            log_event("source.cache_hit", source=self.name, url=url)
            return cached

        self.rate_limiter.acquire()
        client = self._client or httpx.Client(timeout=self._timeout)
        response = client.get(url, params=dict(params or {}), headers=self._headers())
        response.raise_for_status()
        payload = response.json()
        self.cache.set(key, payload)
        log_event("source.fetch", source=self.name, url=url, status=response.status_code)
        return payload

    def _headers(self) -> dict[str, str]:
        """Build auth headers at call time. The value never leaves this frame."""
        if not self.api_key_env:
            return {}
        key = os.environ.get(self.api_key_env)
        if not key:
            raise RuntimeError(
                f"{self.name}: environment variable {self.api_key_env} is not set. "
                "Use a read-only key; see .env.example."
            )
        return {"Authorization": f"Bearer {key}"}

    # -- the verbs that do not exist here -------------------------------

    def post(self, *args: Any, **kwargs: Any) -> Any:
        raise WriteAttempted(f"{self.name} is read-only: this desk never writes to a source")

    put = patch = delete = post

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<{type(self).__name__} {self.name} {self.base_url} read-only>"


def load_fixture(name: str) -> Any:
    """Load a bundled fixture. Public data only; no keys live in this repo."""
    path = Path(__file__).parent / "fixtures" / name
    return json.loads(path.read_text())
