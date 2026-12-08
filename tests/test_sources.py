"""Sources: read-only, cached, rate limited, and quiet about credentials."""

from __future__ import annotations

import httpx
import pytest

from grok_agents.sources.base import (
    DiskCache,
    RateLimiter,
    ReadOnlyHTTPSource,
    Source,
    WriteAttempted,
)
from grok_agents.sources.chain import UNKNOWN_TOKEN_REPORT, ChainSource, StubChainSource
from grok_agents.sources.market import MarketSource, StubMarketSource

FAKE_KEY = "ro_live_this_is_not_a_real_key"


def _source(tmp_path, handler, **kwargs) -> ReadOnlyHTTPSource:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return ReadOnlyHTTPSource(
        name="test",
        base_url="https://example.invalid/api",
        cache=DiskCache(tmp_path / "cache", ttl=60),
        client=client,
        **kwargs,
    )


def test_get_is_the_only_verb(tmp_path) -> None:
    source = _source(tmp_path, lambda request: httpx.Response(200, json={"ok": True}))
    assert isinstance(source, Source)
    for verb in ("post", "put", "patch", "delete"):
        with pytest.raises(WriteAttempted):
            getattr(source, verb)("/anything", {"amount": 1})


def test_second_read_comes_from_cache(tmp_path) -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(200, json={"n": calls["n"]})

    source = _source(tmp_path, handler)
    first = source.get("/pairs", {"limit": 5})
    second = source.get("/pairs", {"limit": 5})
    assert first == second == {"n": 1}
    assert calls["n"] == 1
    # different params are a different key
    source.get("/pairs", {"limit": 6})
    assert calls["n"] == 2


def test_expired_cache_entry_is_a_miss(tmp_path) -> None:
    now = {"t": 1_000.0}
    cache = DiskCache(tmp_path / "cache", ttl=10, clock=lambda: now["t"])
    key = DiskCache.key("https://example.invalid/api/x", None)
    cache.set(key, {"v": 1})
    assert cache.get(key) == {"v": 1}
    now["t"] += 11
    assert cache.get(key) is None


def test_corrupt_cache_entry_is_a_miss_not_a_crash(tmp_path) -> None:
    cache = DiskCache(tmp_path / "cache", ttl=60)
    key = DiskCache.key("u", None)
    cache.set(key, {"v": 1})
    (tmp_path / "cache" / f"{key}.json").write_text("{not json")
    assert cache.get(key) is None


def test_rate_limiter_waits_between_calls() -> None:
    slept: list[float] = []
    now = {"t": 0.0}

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        now["t"] += seconds

    limiter = RateLimiter(rps=2.0, sleep=sleep, clock=lambda: now["t"])
    limiter.acquire()
    limiter.acquire()
    assert slept == [0.5]
    now["t"] += 10.0
    limiter.acquire()
    assert slept == [0.5], "a call after a long gap should not wait"

    with pytest.raises(ValueError):
        RateLimiter(rps=0)


def test_api_key_is_read_from_env_and_never_logged(tmp_path, monkeypatch, capsys) -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(request.headers)
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setenv("DESK_TEST_API_KEY", FAKE_KEY)
    source = _source(tmp_path, handler, api_key_env="DESK_TEST_API_KEY")
    source.get("/whatever")

    assert seen["authorization"] == f"Bearer {FAKE_KEY}"
    captured = capsys.readouterr()
    assert FAKE_KEY not in captured.err + captured.out
    assert "source.fetch" in captured.err


def test_missing_key_fails_with_an_actionable_message(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("DESK_TEST_API_KEY", raising=False)
    source = _source(
        tmp_path,
        lambda request: httpx.Response(200, json={}),
        api_key_env="DESK_TEST_API_KEY",
    )
    with pytest.raises(RuntimeError, match="DESK_TEST_API_KEY"):
        source.get("/whatever")


def test_http_errors_are_not_swallowed(tmp_path) -> None:
    source = _source(tmp_path, lambda request: httpx.Response(429, json={}))
    with pytest.raises(httpx.HTTPStatusError):
        source.get("/whatever")


# -- the stubs -----------------------------------------------------------


def test_real_sources_are_honest_stubs() -> None:
    with pytest.raises(NotImplementedError, match="stub"):
        ChainSource(base_url="https://example.invalid").token_report("x")
    with pytest.raises(NotImplementedError, match="stub"):
        MarketSource(base_url="https://example.invalid").recent_pairs()


def test_unknown_address_fails_closed() -> None:
    """An address the stub has never seen must come back disqualifying."""
    from grok_agents.roles.auditor import Auditor

    report = StubChainSource().token_report("not-an-address-we-know")
    assert report == UNKNOWN_TOKEN_REPORT
    assert Auditor().clear(report).verdict.value == "REJECT"


def test_bundled_fixtures_load_and_have_the_expected_shape() -> None:
    pairs = StubMarketSource().recent_pairs(limit=100)
    assert len(pairs) == 10
    assert all({"address", "symbol", "liquidity_usd"} <= set(pair) for pair in pairs)
    chain = StubChainSource()
    report = chain.token_report(pairs[0]["address"])
    assert report["mint_authority"] == "revoked"
    assert chain.holder_distribution(pairs[0]["address"])["top10_share"] == 0.21


def test_no_secret_shaped_string_in_the_shipped_fixtures() -> None:
    from pathlib import Path

    import grok_agents.sources as sources_pkg

    fixtures = Path(sources_pkg.__file__).parent / "fixtures"
    for path in fixtures.glob("*.json"):
        text = path.read_text().lower()
        for marker in ("api_key", "secret", "private_key", "seed phrase", "bearer "):
            assert marker not in text, f"{path.name} looks like it carries a credential"
