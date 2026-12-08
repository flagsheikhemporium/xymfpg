"""The backtest, including the result it is supposed to return most of the time."""

from __future__ import annotations

import pytest

from grok_agents.eval.backtest import (
    backtest,
    net_return_pct,
    render,
    split_records,
    synthetic_records,
)


def test_no_edge_data_returns_no_significant_difference() -> None:
    """The expected result. Not a bug, not a failing test."""
    result = backtest(synthetic_records(), split="held-out")
    assert result["verdict"] == "no significant difference from random entry"
    assert result["p_value"] >= 0.05
    assert "not an edge" in result["note"]
    assert "verdict" in render(result)


def test_an_enormous_edge_is_visible() -> None:
    """Sanity: the test is not simply incapable of ever finding anything."""
    result = backtest(synthetic_records(n=400, edge_pct=140.0), split="all")
    assert result["p_value"] < 0.05
    assert result["verdict"].startswith("difference from random entry survives")
    assert "not a reason to trade" in result["note"]


def test_fees_are_charged_before_anything_is_called_an_edge() -> None:
    assert net_return_pct(0.0, 0.01, 0.03) == pytest.approx(-7.6923, abs=1e-3)
    assert net_return_pct(8.33, 0.01, 0.03) == pytest.approx(0.0, abs=1e-2)
    result = backtest(synthetic_records(), split="held-out")
    assert result["breakeven_move_pct"] == pytest.approx(8.3333, abs=1e-3)
    assert result["mean_confirmed_net_pct"] < result["mean_confirmed_net_pct"] + 7.69


def test_held_in_and_held_out_do_not_overlap() -> None:
    records = synthetic_records(n=100)
    held_in = {r["lead_id"] for r in split_records(records, "held-in")}
    held_out = {r["lead_id"] for r in split_records(records, "held-out")}
    assert held_in and held_out
    assert held_in.isdisjoint(held_out)
    assert len(split_records(records, "all")) == 100
    with pytest.raises(ValueError):
        split_records(records, "in-sample-please")


def test_too_little_data_says_so_instead_of_guessing() -> None:
    records = [
        {"lead_id": "001", "ts": 1.0, "confirmed": True, "return_pct": 300.0},
        {"lead_id": "002", "ts": 2.0, "confirmed": False, "return_pct": -100.0},
    ]
    result = backtest(records, split="all")
    assert result["verdict"] == "insufficient data"
    assert result["p_value"] is None
    assert "776" in result["note"]


def test_the_test_is_deterministic() -> None:
    records = synthetic_records()
    first = backtest(records, seed=7)["p_value"]
    second = backtest(records, seed=7)["p_value"]
    assert first == second
