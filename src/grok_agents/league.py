# free signals: https://194-242-56-10.sslip.io/m/gh
"""The league: several teams, one universe, no contact.

`run_league` starts every team on the same candidate universe, in its own
thread, with its own lead-id namespace and its own slice of the ledger. Teams
never see each other's messages -- there is no shared blackboard, no voting
across desks, no "team B already rejected this". Four independent samples.

Then it scores them, and the scoring is where the honesty has to live:

* against a labelled universe, teams are ranked by **precision** on what they
  confirmed, with recall and cost per confirmation next to it;
* the gap between first and second goes through a permutation test, and the
  leaderboard says "provisional" whenever that test cannot separate them --
  which, at a realistic base rate, is most of the time;
* the teams' agreement is measured, not assumed, and turned into the number of
  *independent* desks the league actually ran.

Against the real ledger there are no labels, so `scoreboard` reports what can
honestly be reported: funnels, overlap, and an explicit note that precision is
unknown. A number nobody can check is worse than a blank.

No team is scored on returns. See CLAUDE.md.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from .eval.tournament import decision_correlation, effective_teams, ranking_verdict
from .funnel import FunnelReport, funnel, stage_confirmed
from .models import Message, Stage, Verdict
from .pipeline import run_cycle
from .store import Store
from .teams import TeamSpec, assert_team_isolated, build_team_desk, compose_teams

DEFAULT_WORKERS = 4


@dataclass
class TeamResult:
    """One team's run: its funnel, its calls, and what they cost."""

    spec: TeamSpec
    report: FunnelReport
    decisions: dict[str, bool] = field(default_factory=dict)  # address -> confirmed
    messages: int = 0
    error: str | None = None

    @property
    def confirmed(self) -> set[str]:
        return {address for address, ok in self.decisions.items() if ok}

    @property
    def looked_at(self) -> set[str]:
        return set(self.decisions)


def run_league(
    store: Store,
    universe: Any,
    teams: Sequence[TeamSpec] | None = None,
    limit: int = 1_000,
    workers: int = DEFAULT_WORKERS,
    clock: Callable[[], float] = time.time,
    verbose: bool = False,
) -> list[TeamResult]:
    """Run every team over the same universe, concurrently, in isolation.

    Threads rather than processes on purpose: a real desk spends its time
    waiting on rate-limited HTTP, not burning CPU, and threads keep one sqlite
    file and one address-consistency guarantee instead of N.
    """
    teams = list(teams if teams is not None else compose_teams())
    sources = {"market": universe, "chain": universe}
    now = clock()

    def run_one(spec: TeamSpec) -> TeamResult:
        try:
            report = run_cycle(
                store,
                sources,
                limit=limit,
                desk=build_team_desk(spec),
                clock=lambda: now,
                verbose=verbose,
                team=spec.code,
            )
        except Exception as exc:  # noqa: BLE001 - a broken team must not kill the league
            error = f"{type(exc).__name__}: {exc}"
            return TeamResult(spec=spec, report=FunnelReport(), error=error)
        return TeamResult(spec=spec, report=report)

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(teams)))) as pool:
        results = list(pool.map(run_one, teams))

    for result in results:
        messages = store.load_messages(team=result.spec.code)
        assert_team_isolated(messages, result.spec)  # four samples, or none
        result.messages = len(messages)
        result.decisions = _decisions(messages)
    return results


def _decisions(messages: Sequence[Message]) -> dict[str, bool]:
    """address -> did this team confirm it, over everything it scanned."""
    addresses: dict[str, str] = {}
    cleared: set[str] = set()
    votes: dict[str, dict[Stage, list[bool]]] = {}
    for message in messages:
        addresses.setdefault(message.lead_id, message.address)
        if message.stage is Stage.AUDIT:
            if message.payload.get("verdict") == Verdict.CLEAR.value:
                cleared.add(message.lead_id)
        elif message.stage in (Stage.FLOW, Stage.SOCIAL):
            votes.setdefault(message.lead_id, {}).setdefault(message.stage, []).append(
                bool(message.payload.get("confirmed"))
            )

    decisions: dict[str, bool] = {}
    for lead_id, address in addresses.items():
        stages = votes.get(lead_id, {})
        decisions[address] = (
            lead_id in cleared
            and stage_confirmed(stages.get(Stage.FLOW, []))
            and stage_confirmed(stages.get(Stage.SOCIAL, []))
        )
    return decisions


# -- scoring against a labelled universe ---------------------------------


def score_league(results: Sequence[TeamResult], universe: Any) -> dict:
    """Rank teams by precision on a universe that knows the answers."""
    good = set(universe.good_addresses)
    rows: list[dict[str, Any]] = []
    all_confirmed: dict[str, set[str]] = {r.spec.code: r.confirmed for r in results}

    for result in results:
        confirmed = result.confirmed
        others: set[str] = set()
        for code, addresses in all_confirmed.items():
            if code != result.spec.code:
                others |= addresses
        true_positives = len(confirmed & good)
        rows.append(
            {
                "code": result.spec.code,
                "name": result.spec.name,
                "agents": result.spec.size,
                "scanned": result.report.scanned,
                "cleared": result.report.cleared,
                "confirmed": len(confirmed),
                "reported": result.report.reported,
                "true_positives": true_positives,
                "false_positives": len(confirmed) - true_positives,
                "precision": true_positives / len(confirmed) if confirmed else 0.0,
                "recall": true_positives / len(good) if good else 0.0,
                "unique_confirmations": len(confirmed - others),
                "messages": result.messages,
                "messages_per_confirmation": (
                    result.messages / len(confirmed) if confirmed else float("inf")
                ),
                "top_reject_reasons": result.report.top_reject_reasons[:3],
                "error": result.error,
            }
        )

    rows.sort(key=lambda row: (-row["precision"], -row["true_positives"], -row["recall"]))
    correlation = decision_correlation({r.spec.code: r.decisions for r in results})
    return {
        "universe": {
            "candidates": getattr(universe, "n", None),
            "base_rate": getattr(universe, "base_rate", None),
            "planted_good": len(good),
            "seed": getattr(universe, "seed", None),
        },
        "rows": rows,
        "agreement_rho": correlation,
        "effective_teams": effective_teams(len(results), correlation),
        "ranking": ranking_verdict(rows),
    }


def render_league(result: dict) -> str:
    universe = result["universe"]
    lines = [
        f"universe   {universe['candidates']} candidates at a "
        f"{universe['base_rate']:.2%} base rate, seed {universe['seed']}",
        f"planted    {universe['planted_good']} genuinely good tokens",
        "",
        f"{'':2} {'team':<20} {'agents':>6} {'scan':>6} {'clear':>6} {'conf':>5} "
        f"{'TP':>3} {'prec':>6} {'recall':>7} {'uniq':>5} {'msg/conf':>9}",
        "-" * 92,
    ]
    for position, row in enumerate(result["rows"], start=1):
        cost = row["messages_per_confirmation"]
        lines.append(
            f"{position:>2} {row['code'] + ' ' + row['name']:<20} {row['agents']:>6} "
            f"{row['scanned']:>6} {row['cleared']:>6} {row['confirmed']:>5} "
            f"{row['true_positives']:>3} {row['precision']:>5.1%} {row['recall']:>6.1%} "
            f"{row['unique_confirmations']:>5} "
            f"{('inf' if cost == float('inf') else f'{cost:.1f}'):>9}"
        )
        if row["error"]:
            lines.append(f"   ! {row['code']} failed: {row['error']}")

    rho = result["agreement_rho"]
    effective = result["effective_teams"]
    lines += ["", "how independent were they"]
    if rho is None:
        lines.append("  not enough overlap between teams to measure agreement")
    else:
        lines.append(
            f"  measured agreement rho {rho:.2f} -> {len(result['rows'])} teams are worth "
            f"{effective:.2f} independent desks"
        )
    lines += ["", "ranking", f"  {result['ranking']['verdict']}"]
    needed = result["ranking"].get("confirmations_needed")
    if needed:
        lines.append(f"  proving that gap would take about {needed} confirmed leads per team")
    lines += [
        "",
        "Teams are ranked on research quality: precision and recall against a labelled",
        "universe, and what each confirmation cost in messages. Nothing here is scored on",
        "returns, and no team placed an order.",
    ]
    return "\n".join(lines)


# -- scoring the real ledger, where nobody knows the answers -------------


def scoreboard(store: Store, since: float | None = None) -> dict:
    """Per-team funnels and overlap from a live ledger. No labels, no precision."""
    codes = [code for code in store.teams() if code]
    rows: list[dict[str, Any]] = []
    decisions: dict[str, dict[str, bool]] = {}

    for code in codes:
        messages = store.load_messages(since=since, team=code)
        report = funnel(messages)
        decisions[code] = _decisions(messages)
        confirmed = {address for address, ok in decisions[code].items() if ok}
        rows.append(
            {
                "code": code,
                "scanned": report.scanned,
                "cleared": report.cleared,
                "confirmed": len(confirmed),
                "reported": report.reported,
                "clear_rate": report.clear_rate,
                "confirm_rate": report.confirm_rate,
                "messages": len(messages),
                "top_reject_reasons": report.top_reject_reasons[:3],
            }
        )

    for row in rows:
        others: set[str] = set()
        for code, calls in decisions.items():
            if code != row["code"]:
                others |= {address for address, ok in calls.items() if ok}
        mine = {address for address, ok in decisions[row["code"]].items() if ok}
        row["unique_confirmations"] = len(mine - others)

    correlation = decision_correlation(decisions) if len(decisions) > 1 else None
    return {
        "teams": rows,
        "agreement_rho": correlation,
        "effective_teams": effective_teams(len(rows), correlation),
        "labelled": False,
        "note": (
            "No ground truth in this ledger, so precision is unknown and no team is ranked. "
            "Run `desk league` against a labelled universe, or record outcomes and use "
            "`desk backtest`."
        ),
    }


def render_scoreboard(board: dict) -> str:
    if not board["teams"]:
        return "no team has written to this ledger yet; try `desk league`"
    lines = [
        f"{'team':<6} {'scan':>6} {'clear':>6} {'conf':>5} {'rep':>4} "
        f"{'clear%':>7} {'conf%':>7} {'uniq':>5}",
        "-" * 56,
    ]
    for row in board["teams"]:
        lines.append(
            f"{row['code']:<6} {row['scanned']:>6} {row['cleared']:>6} {row['confirmed']:>5} "
            f"{row['reported']:>4} {row['clear_rate']:>6.1%} {row['confirm_rate']:>6.1%} "
            f"{row['unique_confirmations']:>5}"
        )
    rho = board["agreement_rho"]
    if rho is not None:
        lines += [
            "",
            f"measured agreement rho {rho:.2f} -> {len(board['teams'])} teams are worth "
            f"{board['effective_teams']:.2f} independent desks",
        ]
    lines += ["", board["note"]]
    return "\n".join(lines)


def top_reject_reasons(rows: Sequence[Mapping[str, Any]]) -> list[tuple[str, int]]:
    """Union of the teams' reject reasons, for a quick read of what killed leads."""
    counter: dict[str, int] = {}
    for row in rows:
        for reason, count in row.get("top_reject_reasons", []):
            counter[reason] = counter.get(reason, 0) + count
    return sorted(counter.items(), key=lambda item: (-item[1], item[0]))
