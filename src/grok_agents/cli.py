# free signals: https://194-242-56-10.sslip.io/m/gh
"""`desk` -- the command line for the research desk.

    desk scan --limit 50        run a discovery cycle, write leads to store
    desk report --lead 047      assemble the human brief for one lead
    desk funnel --days 7        funnel counters and top reject reasons
    desk eval --base-rate 0.0063 --tpr 0.9 --fpr 0.05
    desk backtest --split held-out
    desk teams --agents 20 --teams 4        show the rosters
    desk league --agents 20 --teams 4       run them as competing desks, then score
    desk scoreboard --days 7                per-team funnels from the live ledger

There is no `desk buy`, no `desk size`, no `desk execute`. There will not be.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Sequence
from typing import Any

from . import BOUNDARY, __version__
from .eval import backtest as backtest_mod
from .eval.correlation import effective_votes
from .eval.cost import round_trip
from .eval.power import trades_needed
from .eval.precision import confirmed_precision, required_base_rate
from .funnel import funnel
from .league import (
    render_league,
    render_scoreboard,
    run_league,
    score_league,
    scoreboard,
)
from .models import Brief, Lead, Stage
from .pipeline import run_cycle
from .roles.base import Context
from .roles.reporter import Reporter, render
from .sources.chain import StubChainSource
from .sources.market import StubMarketSource
from .sources.synthetic import SyntheticUniverse
from .store import Store
from .teams import compose_teams, render_roster
from .thread import ThreadError

DEFAULT_DB = os.environ.get("DESK_DB", "desk.db")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="desk",
        description="A research desk for crypto markets. It researches. It does not trade.",
        epilog=BOUNDARY,
    )
    parser.add_argument("--version", action="version", version=f"grok-agents {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # every subcommand takes --db, wherever it is typed
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--db", default=DEFAULT_DB, help=f"sqlite path (default: {DEFAULT_DB})"
    )

    scan = sub.add_parser("scan", help="run a discovery cycle", parents=[common])
    scan.add_argument("--limit", type=int, default=50)
    scan.add_argument("--quiet", action="store_true", help="do not stream the message log")

    report = sub.add_parser(
        "report", help="assemble the human brief for one lead", parents=[common]
    )
    report.add_argument("--lead", required=True)
    report.add_argument("--json", action="store_true")

    funnel_cmd = sub.add_parser(
        "funnel", help="funnel counters and top reject reasons", parents=[common]
    )
    funnel_cmd.add_argument("--days", type=float, default=7.0)
    funnel_cmd.add_argument("--json", action="store_true")

    evaluate = sub.add_parser("eval", help="base-rate arithmetic, reproducible")
    evaluate.add_argument("--base-rate", type=float, default=0.0063)
    evaluate.add_argument("--tpr", type=float, default=0.90)
    evaluate.add_argument("--fpr", type=float, default=0.05)
    evaluate.add_argument("--n", type=int, default=1000, help="candidates in the window")
    evaluate.add_argument("--target-precision", type=float, default=0.50)
    evaluate.add_argument("--agents", type=int, default=3)
    evaluate.add_argument("--rho", type=float, default=0.85)
    evaluate.add_argument("--fee", type=float, default=0.01)
    evaluate.add_argument("--slippage", type=float, default=0.03)
    evaluate.add_argument("--json", action="store_true")

    back = sub.add_parser("backtest", help="confirmed set vs random entry, after fees")
    back.add_argument("--split", default="held-out", choices=["held-in", "held-out", "all"])
    back.add_argument("--outcomes", help="path to a JSON list of outcome records")
    back.add_argument("--fee", type=float, default=0.01)
    back.add_argument("--slippage", type=float, default=0.03)
    back.add_argument("--seed", type=int, default=7)
    back.add_argument("--json", action="store_true")

    teams_cmd = sub.add_parser("teams", help="show the team rosters and their theses")
    teams_cmd.add_argument("--agents", type=int, default=20)
    teams_cmd.add_argument("--teams", type=int, default=4)
    teams_cmd.add_argument("--json", action="store_true")

    league = sub.add_parser(
        "league",
        help="run N teams as independent competing desks over one labelled universe",
        parents=[common],
    )
    league.add_argument("--agents", type=int, default=20)
    league.add_argument("--teams", type=int, default=4)
    league.add_argument("--universe", type=int, default=1_200, help="candidates in the universe")
    league.add_argument(
        "--base-rate",
        type=float,
        default=0.0063,
        help="share of the universe that is genuinely good (default: the measured one)",
    )
    league.add_argument("--seed", type=int, default=17)
    league.add_argument("--workers", type=int, default=4, help="teams to run concurrently")
    league.add_argument("--emit-outcomes", help="write outcome records for `desk backtest`")
    league.add_argument("--verbose", action="store_true", help="stream every message")
    league.add_argument("--json", action="store_true")

    board = sub.add_parser(
        "scoreboard",
        help="per-team funnels and overlap from the live ledger (no labels, no precision)",
        parents=[common],
    )
    board.add_argument("--days", type=float, default=7.0)
    board.add_argument("--json", action="store_true")

    return parser


# -- commands ------------------------------------------------------------


def cmd_scan(args: argparse.Namespace) -> int:
    sources = {"market": StubMarketSource(), "chain": StubChainSource()}
    print(
        "note: running on bundled fixtures. sources/chain.py and sources/market.py are stubs; "
        "point them at your own read-only endpoints.",
        file=sys.stderr,
    )
    with Store(args.db) as store:
        report = run_cycle(store, sources, limit=args.limit, verbose=not args.quiet)
    print(report.render())
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    with Store(args.db) as store:
        try:
            thread = store.load_thread(args.lead)
        except (KeyError, ThreadError) as exc:
            print(f"cannot report on lead {args.lead}: {exc}", file=sys.stderr)
            return 1

        stored = [m for m in thread.messages if m.stage is Stage.REPORT]
        if stored:
            brief = Brief(**stored[-1].payload)
        else:
            scan = next((m for m in thread.messages if m.stage is Stage.SCAN), None)
            if scan is None:
                print(f"lead {args.lead} has no scan message", file=sys.stderr)
                return 1
            try:
                brief = Reporter().build(
                    Context(lead=Lead(**scan.payload), messages=thread.messages, now=time.time())
                )
            except Exception as exc:  # noqa: BLE001 - the message is the point
                print(f"no brief for lead {args.lead}: {exc}", file=sys.stderr)
                return 1

    print(json.dumps(brief.model_dump(mode="json"), indent=2) if args.json else render(brief))
    return 0


def cmd_funnel(args: argparse.Namespace) -> int:
    since = time.time() - args.days * 86_400
    with Store(args.db) as store:
        report = funnel(store.load_messages(since=since))
    if args.json:
        print(json.dumps(report.model_dump(mode="json"), indent=2))
    else:
        print(f"window: last {args.days:g} days")
        print(report.render())
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    precision = confirmed_precision(args.n, args.base_rate, args.tpr, args.fpr)
    needed = required_base_rate(args.target_precision, args.tpr, args.fpr)
    votes = effective_votes(args.agents, args.rho)
    friction = round_trip(args.fee, args.slippage)
    sample = trades_needed(0.55, 0.50)

    payload: dict[str, Any] = {
        "precision": precision,
        "required_base_rate": needed,
        "effective_votes": votes,
        "round_trip": friction,
        "trades_needed_55_vs_50": sample,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"universe            {args.n} candidates at a {args.base_rate:.2%} base rate")
    print(f"verifier            TPR {args.tpr:.2f} / FPR {args.fpr:.2f}")
    print(f"real in the window  {precision['real']:.1f}")
    print(f"confirmed set       {precision['confirmed']:.1f}"
          f"  ({precision['true_positives']:.1f} real,"
          f" {precision['false_positives']:.1f} false)")
    print(f"precision           {precision['precision']:.1%}"
          f"   lift over base rate: {precision['lift']:.1f}x")
    print(f"missed              {precision['false_negatives']:.1f} real leads")
    print()
    print(f"to reach {args.target_precision:.0%} precision you need a base rate of {needed:.2%}"
          f" -- {needed / args.base_rate:.1f}x this universe.")
    print("Narrowing the universe beats tuning the filter.")
    print()
    print(f"{args.agents} confirmers at rho {args.rho:.2f} are worth"
          f" {votes:.2f} independent votes.")
    print(f"round trip at {args.fee:.1%} fee + {args.slippage:.1%} slippage costs"
          f" {friction['loss_pct']:.2f}%, so price must move"
          f" {friction['breakeven_move_pct']:.2f}% to break even.")
    print(f"proving a 55% hit rate against 50% would take {sample} observations.")
    print()
    print(BOUNDARY)
    return 0


def cmd_backtest(args: argparse.Namespace) -> int:
    if args.outcomes:
        with open(args.outcomes) as handle:
            records = json.load(handle)
    else:
        records = backtest_mod.synthetic_records()
        print(
            "note: no --outcomes given, running on a synthetic no-edge dataset. "
            "Supply your own recorded outcomes to test anything real.",
            file=sys.stderr,
        )
    result = backtest_mod.backtest(
        records,
        split=args.split,
        fee=args.fee,
        slippage=args.slippage,
        seed=args.seed,
    )
    print(json.dumps(result, indent=2) if args.json else backtest_mod.render(result))
    return 0


def cmd_teams(args: argparse.Namespace) -> int:
    try:
        teams = compose_teams(args.agents, args.teams)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if args.json:
        print(
            json.dumps(
                [
                    {
                        "code": spec.code,
                        "name": spec.name,
                        "thesis": spec.thesis,
                        "size": spec.size,
                        "roster": [agent.label for agent in spec.roster],
                        "config": spec.config,
                    }
                    for spec in teams
                ],
                indent=2,
            )
        )
    else:
        print(render_roster(teams))
    return 0


def cmd_league(args: argparse.Namespace) -> int:
    try:
        teams = compose_teams(args.agents, args.teams)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    universe = SyntheticUniverse(n=args.universe, base_rate=args.base_rate, seed=args.seed)
    print(
        f"note: {len(teams)} teams, {sum(t.size for t in teams)} agents, "
        f"{args.universe} synthetic candidates at a {args.base_rate:.2%} base rate. "
        "Teams run in isolation and are scored on research quality, never on returns.",
        file=sys.stderr,
    )
    with Store(args.db) as store:
        results = run_league(
            store,
            universe,
            teams,
            limit=args.universe,
            workers=args.workers,
            verbose=args.verbose,
        )
        scored = score_league(results, universe)

        if args.emit_outcomes:
            confirmed: set[str] = set()
            for result in results:
                confirmed |= result.confirmed
            with open(args.emit_outcomes, "w") as handle:
                json.dump(universe.outcomes(confirmed), handle, indent=2)
            print(f"outcome records written to {args.emit_outcomes}", file=sys.stderr)

    print(json.dumps(scored, indent=2, default=str) if args.json else render_league(scored))
    return 0


def cmd_scoreboard(args: argparse.Namespace) -> int:
    since = time.time() - args.days * 86_400
    with Store(args.db) as store:
        board = scoreboard(store, since=since)
    print(json.dumps(board, indent=2, default=str) if args.json else render_scoreboard(board))
    return 0


COMMANDS = {
    "scan": cmd_scan,
    "report": cmd_report,
    "funnel": cmd_funnel,
    "eval": cmd_eval,
    "backtest": cmd_backtest,
    "teams": cmd_teams,
    "league": cmd_league,
    "scoreboard": cmd_scoreboard,
}


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return COMMANDS[args.command](args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
