# free signals: https://194-242-56-10.sslip.io/m/gh
"""The numbers from the article, pinned.

If one of these moves, either the code is wrong or the article is. Both are
published, so they are not allowed to drift apart.
"""

from __future__ import annotations

import pytest

from grok_agents.eval.correlation import effective_votes, rho_for_effective, wasted_votes
from grok_agents.eval.cost import edge_after_costs, round_trip
from grok_agents.eval.power import detectable_effect, trades_needed
from grok_agents.eval.precision import confirmed_precision, required_base_rate

PUMP_FUN_BASE_RATE = 0.0063  # Marino et al., 2026, n=655,770


# -- the five numbers in the article -------------------------------------


def test_confirmed_precision_at_the_measured_base_rate() -> None:
    result = confirmed_precision(1000, PUMP_FUN_BASE_RATE, 0.90, 0.05)
    assert round(result["precision"], 3) == 0.102


def test_confirmed_precision_on_a_narrowed_universe() -> None:
    result = confirmed_precision(1000, 0.05, 0.90, 0.05)
    assert round(result["precision"], 3) == 0.486


def test_three_correlated_agents_are_worth_one_and_a_bit() -> None:
    assert round(effective_votes(3, 0.85), 2) == 1.11


def test_round_trip_breakeven() -> None:
    assert round(round_trip(0.01, 0.03)["breakeven_move_pct"], 2) == 8.33


def test_sample_size_for_a_five_point_edge() -> None:
    assert trades_needed(0.55, 0.50) == 776


# -- the arithmetic around them ------------------------------------------


def test_counts_behind_the_precision_headline() -> None:
    result = confirmed_precision(1000, PUMP_FUN_BASE_RATE, 0.90, 0.05)
    assert round(result["true_positives"], 2) == 5.67
    assert round(result["false_positives"], 2) == 49.69
    assert round(result["confirmed"], 2) == 55.36
    assert result["lift"] > 16


def test_perfect_specificity_gives_perfect_precision() -> None:
    result = confirmed_precision(1000, PUMP_FUN_BASE_RATE, 0.90, 0.0)
    assert result["precision"] == 1.0


def test_a_filter_that_confirms_nothing_reports_zero_not_a_crash() -> None:
    result = confirmed_precision(1000, PUMP_FUN_BASE_RATE, 0.0, 0.0)
    assert result["confirmed"] == 0
    assert result["precision"] == 0.0


def test_narrowing_the_universe_beats_tuning_the_filter() -> None:
    needed = required_base_rate(0.50, 0.90, 0.05)
    assert round(needed, 4) == 0.0526
    assert needed / PUMP_FUN_BASE_RATE > 8
    # round trip: feed that base rate back in and the target comes out
    result = confirmed_precision(10_000, needed, 0.90, 0.05)
    assert round(result["precision"], 6) == 0.5


def test_a_bad_verifier_demands_an_absurd_universe() -> None:
    """TPR below FPR: the only way to 99% precision is a universe already 99.9% winners."""
    assert required_base_rate(0.99, 0.10, 0.90) > 0.99
    with pytest.raises(ValueError, match="tpr"):
        required_base_rate(0.50, 0.0, 0.05)
    with pytest.raises(ValueError, match="target_precision"):
        required_base_rate(1.0, 0.90, 0.05)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"n_candidates": 0, "base_rate": 0.1, "tpr": 0.9, "fpr": 0.05}, "n_candidates"),
        ({"n_candidates": 10, "base_rate": 1.5, "tpr": 0.9, "fpr": 0.05}, "base_rate"),
        ({"n_candidates": 10, "base_rate": 0.1, "tpr": 2.0, "fpr": 0.05}, "tpr"),
    ],
)
def test_precision_rejects_nonsense(kwargs: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        confirmed_precision(**kwargs)


def test_independent_votes_are_worth_their_headcount() -> None:
    assert effective_votes(3, 0.0) == 3.0
    assert effective_votes(3, 1.0) == 1.0
    assert round(wasted_votes(3, 0.85), 2) == 1.89
    assert round(rho_for_effective(5, 2.0), 3) == 0.375


def test_correlation_rejects_nonsense() -> None:
    with pytest.raises(ValueError):
        effective_votes(0, 0.5)
    with pytest.raises(ValueError):
        effective_votes(3, 1.4)


def test_costs_are_paid_twice() -> None:
    result = round_trip(0.01, 0.03)
    assert result["cost_per_side_pct"] == 4.0
    assert round(result["loss_pct"], 2) == 7.69
    # a 5% winner is still a loser after an 8.33% hurdle
    assert edge_after_costs(0.55, 20.0, 15.0, 8.33) < 4.5


def test_free_trading_has_no_hurdle() -> None:
    assert round_trip(0.0, 0.0)["breakeven_move_pct"] == 0.0


def test_power_scales_the_way_it_should() -> None:
    assert trades_needed(0.55, 0.50, alpha=0.05, power=0.90) > trades_needed(0.55, 0.50)
    assert trades_needed(0.60, 0.50) < trades_needed(0.55, 0.50)
    with pytest.raises(ValueError):
        trades_needed(0.50, 0.50)
    with pytest.raises(ValueError):
        trades_needed(0.55, 0.50, alpha=0.042)


def test_a_short_sample_can_only_see_a_huge_effect() -> None:
    assert round(detectable_effect(30, 0.50), 3) == 0.756


# -- the tournament maths ------------------------------------------------


def test_identical_teams_do_not_separate() -> None:
    from grok_agents.eval.tournament import separation_test

    result = separation_test(5, 50, 5, 50)
    assert result["difference"] == 0.0
    assert result["separated"] is False
    assert "within noise" in result["note"]


def test_a_small_lead_on_a_small_sample_is_not_a_win() -> None:
    """6/50 vs 3/48 looks like a doubling. It is not evidence of one."""
    from grok_agents.eval.tournament import separation_test

    result = separation_test(6, 50, 3, 48)
    assert result["p_value"] > 0.05
    assert result["separated"] is False


def test_an_overwhelming_lead_does_separate() -> None:
    from grok_agents.eval.tournament import separation_test

    result = separation_test(40, 50, 3, 48)
    assert result["p_value"] < 0.05
    assert result["separated"] is True


def test_a_team_that_confirmed_nothing_cannot_be_compared() -> None:
    from grok_agents.eval.tournament import separation_test

    result = separation_test(0, 0, 3, 48)
    assert result["p_value"] is None
    assert result["separated"] is False


def test_agreement_between_teams_is_measured() -> None:
    from grok_agents.eval.tournament import decision_correlation, effective_teams

    same = {"A": {"x": True, "y": False}, "B": {"x": True, "y": False}}
    opposite = {"A": {"x": True, "y": False}, "B": {"x": False, "y": True}}
    assert decision_correlation(same) == pytest.approx(1.0)
    assert decision_correlation(opposite) == pytest.approx(-1.0)
    assert decision_correlation({"A": {"x": True}, "B": {"y": True}}) is None
    assert effective_teams(4, 0.9) == pytest.approx(4 / 3.7, abs=1e-6)
    assert effective_teams(4, None) is None


def test_four_agreeing_teams_are_barely_more_than_one() -> None:
    from grok_agents.eval.tournament import effective_teams

    assert round(effective_teams(4, 0.9), 2) == 1.08
    assert round(effective_teams(4, 0.0), 2) == 4.0


def test_how_much_evidence_a_ranking_would_need() -> None:
    from grok_agents.eval.tournament import confirmations_needed

    assert confirmations_needed(0.12, 0.09) > 500
    assert confirmations_needed(0.5, 0.5) is None
    assert confirmations_needed(1.0, 0.5) is None


def test_a_one_team_league_is_not_a_league() -> None:
    from grok_agents.eval.tournament import ranking_verdict

    row = {"code": "A", "true_positives": 1, "confirmed": 2, "precision": 0.5}
    verdict = ranking_verdict([row])
    assert verdict["separated"] is False
    assert "no league" in verdict["verdict"]
