"""The labelled universe, including the ceiling it puts on everyone."""

from __future__ import annotations

import pytest

from grok_agents.roles.auditor import Auditor
from grok_agents.sources.synthetic import SyntheticUniverse


def test_the_universe_is_deterministic() -> None:
    a = SyntheticUniverse(n=200, base_rate=0.05, seed=3)
    b = SyntheticUniverse(n=200, base_rate=0.05, seed=3)
    assert a.recent_pairs(200) == b.recent_pairs(200)
    assert a.good_addresses == b.good_addresses
    c = SyntheticUniverse(n=200, base_rate=0.05, seed=4)
    assert c.good_addresses != a.good_addresses


def test_the_planted_base_rate_is_roughly_what_was_asked_for() -> None:
    universe = SyntheticUniverse(n=4_000, base_rate=0.05, seed=9)
    assert 0.03 < universe.planted / universe.n < 0.07


def test_only_the_scorer_knows_the_truth() -> None:
    universe = SyntheticUniverse(n=100, base_rate=0.10, seed=5)
    pairs = universe.recent_pairs(100)
    assert all("good" not in pair for pair in pairs), "the label must not leak into the feed"
    assert all("good" not in universe.token_report(p["address"]) for p in pairs)
    assert all("good" not in universe.social_activity(p["address"]) for p in pairs)


def test_impostors_put_a_ceiling_on_precision() -> None:
    """The point of the whole repo, as a test.

    Take the most generous possible filter -- confirm every token that reads
    clean on every field the desk can see -- and precision is still capped by
    the impostor rate, not by how clever the filter is.
    """
    universe = SyntheticUniverse(n=3_000, base_rate=0.0063, seed=21)
    clean = {
        pair["address"]
        for pair in universe.recent_pairs(3_000)
        if Auditor().clear(universe.token_report(pair["address"])).verdict.value == "CLEAR"
    }
    assert clean, "an oracle filter should still clear something"
    precision = len(clean & universe.good_addresses) / len(clean)
    assert precision < 0.25, "no filter can beat the base rate; this one must not either"


def test_an_unknown_address_fails_closed() -> None:
    universe = SyntheticUniverse(n=10, base_rate=0.5, seed=1)
    report = universe.token_report("never-seen")
    assert report["mint_authority"] == "unknown"
    assert Auditor().clear(report).verdict.value == "REJECT"
    assert universe.truth("never-seen") is False
    assert universe.holder_distribution("never-seen")["top10_share"] == 1.0


def test_outcomes_are_recorded_for_the_backtest() -> None:
    universe = SyntheticUniverse(n=50, base_rate=0.2, seed=7)
    confirmed = set(list(universe.good_addresses)[:1])
    records = universe.outcomes(confirmed)
    assert len(records) == 50
    assert sum(1 for r in records if r["confirmed"]) == len(confirmed)
    assert all({"lead_id", "ts", "confirmed", "return_pct"} <= set(r) for r in records)


def test_good_tokens_are_a_lottery_not_a_promise() -> None:
    """If every good token printed a profit, the backtest would learn nothing real."""
    universe = SyntheticUniverse(n=2_000, base_rate=0.30, seed=11)
    losers = sum(1 for address in universe.good_addresses if universe.outcome(address) < 0)
    assert losers > 0.2 * universe.planted


def test_the_universe_refuses_nonsense() -> None:
    with pytest.raises(ValueError):
        SyntheticUniverse(n=0)
    with pytest.raises(ValueError):
        SyntheticUniverse(n=10, base_rate=1.5)
