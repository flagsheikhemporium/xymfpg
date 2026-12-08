# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""The five commands, and the ones that must not exist."""

from __future__ import annotations

import json

import pytest

from grok_agents.cli import build_parser, main


def test_scan_then_funnel_then_report(tmp_path, capsys) -> None:
    db = str(tmp_path / "desk.db")

    assert main(["scan", "--limit", "50", "--db", db, "--quiet"]) == 0
    scan_output = capsys.readouterr().out
    assert "scanned      7" in scan_output
    assert "confirmed    1" in scan_output

    assert main(["funnel", "--days", "7", "--db", db, "--json"]) == 0
    funnel_payload = json.loads(capsys.readouterr().out)
    assert funnel_payload["cleared"] == 3
    assert funnel_payload["confirm_rate"] == pytest.approx(1 / 3)

    assert main(["report", "--lead", "001", "--db", db]) == 0
    brief = capsys.readouterr().out
    assert "Not a recommendation" in brief
    assert "base rate" in brief


def test_report_on_a_lead_that_does_not_exist(tmp_path, capsys) -> None:
    db = str(tmp_path / "desk.db")
    main(["scan", "--limit", "50", "--db", db, "--quiet"])
    capsys.readouterr()
    assert main(["report", "--lead", "999", "--db", db]) == 1
    assert "cannot report" in capsys.readouterr().err


def test_report_on_a_rejected_lead_explains_itself(tmp_path, capsys) -> None:
    db = str(tmp_path / "desk.db")
    main(["scan", "--limit", "50", "--db", db, "--quiet"])
    capsys.readouterr()
    # 004 is the live-mint-authority fixture: rejected, so it never got confirmers
    assert main(["report", "--lead", "004", "--db", db]) == 1
    assert "no brief for lead 004" in capsys.readouterr().err


def test_eval_prints_the_article_numbers(capsys) -> None:
    assert main(["eval", "--base-rate", "0.0063", "--tpr", "0.9", "--fpr", "0.05"]) == 0
    output = capsys.readouterr().out
    assert "10.2%" in output
    assert "5.26%" in output  # the base rate 50% precision would need
    assert "1.11 independent votes" in output
    assert "8.33% to break even" in output
    assert "776 observations" in output


def test_eval_json_is_machine_readable(capsys) -> None:
    assert main(["eval", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert round(payload["precision"]["precision"], 3) == 0.102
    assert payload["trades_needed_55_vs_50"] == 776


def test_backtest_defaults_to_the_honest_answer(capsys) -> None:
    assert main(["backtest", "--split", "held-out"]) == 0
    captured = capsys.readouterr()
    assert "no significant difference" in captured.out
    assert "synthetic" in captured.err


def test_backtest_reads_recorded_outcomes(tmp_path, capsys) -> None:
    records = [
        {"lead_id": f"{i:03d}", "ts": float(i), "confirmed": i % 4 == 0, "return_pct": -30.0 + i}
        for i in range(40)
    ]
    path = tmp_path / "outcomes.json"
    path.write_text(json.dumps(records))
    assert main(["backtest", "--outcomes", str(path), "--split", "all", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["n_records"] == 40
    assert payload["n_confirmed"] == 10


def test_there_is_no_command_that_could_place_an_order() -> None:
    parser = build_parser()
    actions = [a for a in parser._actions if hasattr(a, "choices") and a.choices]
    commands = set()
    for action in actions:
        commands.update(action.choices)
    assert commands == {
        "scan",
        "report",
        "funnel",
        "eval",
        "backtest",
        "teams",
        "league",
        "scoreboard",
    }
    for forbidden in ("buy", "sell", "trade", "execute", "size", "order", "swap"):
        assert forbidden not in commands
        with pytest.raises(SystemExit):
            parser.parse_args([forbidden])


# -- teams, league, scoreboard -------------------------------------------


def test_teams_shows_the_rosters(capsys) -> None:
    assert main(["teams", "--agents", "20", "--teams", "4"]) == 0
    output = capsys.readouterr().out
    assert "4 teams, 20 agents" in output
    assert output.count("agents   scout") == 4


def test_teams_json_carries_the_thresholds(capsys) -> None:
    assert main(["teams", "--agents", "28", "--teams", "4", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload) == 4
    assert payload[0]["roster"].count("A.flow2") == 1
    assert payload[0]["config"]["scout"]["min_liquidity_usd"] > 0


def test_an_impossible_roster_is_refused(capsys) -> None:
    assert main(["teams", "--agents", "7", "--teams", "4"]) == 1
    assert "at least" in capsys.readouterr().err


def test_league_runs_four_desks_and_scores_them(tmp_path, capsys) -> None:
    db = str(tmp_path / "league.db")
    outcomes = tmp_path / "outcomes.json"
    code = main(
        [
            "league",
            "--agents", "20",
            "--teams", "4",
            "--universe", "300",
            "--base-rate", "0.05",
            "--seed", "23",
            "--db", db,
            "--emit-outcomes", str(outcomes),
        ]
    )
    assert code == 0
    captured = capsys.readouterr()
    assert "4 teams, 20 agents" in captured.err
    assert "planted" in captured.out
    assert "independent desks" in captured.out
    assert "no team placed an order" in captured.out

    records = json.loads(outcomes.read_text())
    assert len(records) == 300
    assert any(record["confirmed"] for record in records)

    # the ledger is now readable as a scoreboard, without labels
    assert main(["scoreboard", "--days", "7", "--db", db]) == 0
    board = capsys.readouterr().out
    assert "precision is unknown" in board
    for code_letter in ("A", "B", "C", "D"):
        assert code_letter in board


def test_league_json_is_machine_readable(tmp_path, capsys) -> None:
    db = str(tmp_path / "league.db")
    assert (
        main(
            ["league", "--universe", "150", "--base-rate", "0.1", "--seed", "3", "--db", db,
             "--json"]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["rows"]) == 4
    assert payload["universe"]["candidates"] == 150
    assert "verdict" in payload["ranking"]


def test_scoreboard_on_an_untouched_ledger(tmp_path, capsys) -> None:
    assert main(["scoreboard", "--db", str(tmp_path / "empty.db")]) == 0
    assert "no team has written" in capsys.readouterr().out
