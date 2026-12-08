# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""Four desks, one universe, no contact -- and a scoreboard that can say "no"."""

from __future__ import annotations

import pytest

from grok_agents.league import (
    render_league,
    render_scoreboard,
    run_league,
    score_league,
    scoreboard,
)
from grok_agents.sources.synthetic import SyntheticUniverse
from grok_agents.store import Store
from grok_agents.teams import compose_teams
from grok_agents.thread import assert_address_consistent

UNIVERSE = {"n": 300, "base_rate": 0.05, "seed": 23}


@pytest.fixture
def league(tmp_path):
    universe = SyntheticUniverse(**UNIVERSE)
    with Store(tmp_path / "league.db") as store:
        results = run_league(
            store,
            universe,
            compose_teams(20, 4),
            limit=300,
            workers=4,
            clock=lambda: 1_000.0,
        )
        yield results, universe, store


def test_every_team_ran_and_scanned_something(league) -> None:
    results, _, _ = league
    assert len(results) == 4
    assert all(result.error is None for result in results)
    assert sum(result.report.scanned for result in results) > 0


def test_teams_never_touch_each_other_s_ledger(league) -> None:
    """The claim the whole league rests on: four samples, not one counted four times."""
    _, _, store = league
    for code in ("A", "B", "C", "D"):
        messages = store.load_messages(team=code)
        assert messages, f"team {code} wrote nothing"
        assert {m.team for m in messages} == {code}
        assert all(m.lead_id.startswith(f"{code}-") for m in messages)
    everything = store.load_messages()
    assert len(everything) == sum(len(store.load_messages(team=c)) for c in "ABCD")


def test_concurrency_did_not_corrupt_a_single_thread(league) -> None:
    _, _, store = league
    messages = store.load_messages()
    for lead in store.iter_leads():
        assert_address_consistent(lead.lead_id, messages)
        thread = store.load_thread(lead.lead_id)
        assert thread.stages[0].value == "scan"


def test_scoring_ranks_by_precision_and_refuses_to_crown_on_noise(league) -> None:
    results, universe, _ = league
    scored = score_league(results, universe)
    rows = scored["rows"]
    assert len(rows) == 4
    assert [row["precision"] for row in rows] == sorted(
        (row["precision"] for row in rows), reverse=True
    )
    assert scored["universe"]["planted_good"] == universe.planted
    assert "verdict" in scored["ranking"]
    assert isinstance(scored["ranking"]["separated"], bool)


def test_a_teams_score_is_never_a_profit(league) -> None:
    """Boundary: teams compete on research quality. A P&L column would be a breach."""
    results, universe, store = league
    scored = score_league(results, universe)
    forbidden = ("pnl", "profit", "return", "roi", "equity", "position")
    for row in scored["rows"]:
        for key in row:
            assert not any(word in key.lower() for word in forbidden)
    for row in scoreboard(store)["teams"]:
        for key in row:
            assert not any(word in key.lower() for word in forbidden)


def test_agreement_is_measured_not_assumed(league) -> None:
    results, universe, _ = league
    scored = score_league(results, universe)
    rho = scored["agreement_rho"]
    assert rho is None or -1.0 <= rho <= 1.0
    if rho is not None:
        assert 1.0 <= scored["effective_teams"] <= 4.0


def test_the_league_is_deterministic(tmp_path) -> None:
    def run(path):
        universe = SyntheticUniverse(**UNIVERSE)
        with Store(path) as store:
            results = run_league(
                store, universe, compose_teams(20, 4), limit=300, workers=4, clock=lambda: 1.0
            )
            return score_league(results, universe)

    first = run(tmp_path / "a.db")
    second = run(tmp_path / "b.db")
    assert [row["code"] for row in first["rows"]] == [row["code"] for row in second["rows"]]
    assert [row["confirmed"] for row in first["rows"]] == [
        row["confirmed"] for row in second["rows"]
    ]


def test_one_broken_desk_does_not_kill_the_league(tmp_path, monkeypatch) -> None:
    import grok_agents.league as league_module

    original = league_module.build_team_desk

    def explode(spec, *args, **kwargs):
        if spec.code == "B":
            raise RuntimeError("B's auditor fell over")
        return original(spec, *args, **kwargs)

    monkeypatch.setattr(league_module, "build_team_desk", explode)
    universe = SyntheticUniverse(n=120, base_rate=0.1, seed=5)
    with Store(tmp_path / "league.db") as store:
        results = run_league(
            store, universe, compose_teams(20, 4), limit=120, workers=4, clock=lambda: 1.0
        )
    broken = [r for r in results if r.spec.code == "B"]
    assert broken and "fell over" in broken[0].error
    assert all(r.error is None for r in results if r.spec.code != "B")


def test_the_unlabelled_scoreboard_admits_what_it_cannot_know(league) -> None:
    _, _, store = league
    board = scoreboard(store)
    assert board["labelled"] is False
    assert "precision is unknown" in board["note"]
    assert {row["code"] for row in board["teams"]} == {"A", "B", "C", "D"}
    assert all("precision" not in row for row in board["teams"])
    assert "no team is ranked" in render_scoreboard(board)


def test_an_empty_ledger_scores_gracefully(tmp_path) -> None:
    with Store(tmp_path / "empty.db") as store:
        board = scoreboard(store)
    assert board["teams"] == []
    assert "no team has written" in render_scoreboard(board)


def test_the_league_renders_for_humans(league) -> None:
    results, universe, _ = league
    text = render_league(score_league(results, universe))
    assert "planted" in text
    assert "independent desks" in text
    assert "no team placed an order" in text
