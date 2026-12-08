# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Did the confirmed set beat a coin flip, after fees, out of sample?

The honest answer is usually no, and this module is built to be able to say so.
"no significant difference" is the expected result, not a bug: with a 0.63% base
rate and a few hundred observations, a real edge would have to be enormous to
separate from noise (see eval.power.trades_needed).

Nothing here trades. It scores a historical record of leads the desk already
reported and outcomes someone else recorded.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from typing import Any

from .cost import round_trip
from .power import trades_needed

#: Records look like: {"lead_id": "047", "ts": 1.0, "confirmed": True, "return_pct": -12.0}
Record = dict[str, Any]


def net_return_pct(gross_pct: float, fee: float, slippage: float) -> float:
    """Gross move, minus the friction of getting in and back out."""
    kept = (1.0 - (fee + slippage)) / (1.0 + (fee + slippage))
    return ((1.0 + gross_pct / 100.0) * kept - 1.0) * 100.0


def split_records(records: Sequence[Record], split: str = "held-out") -> list[Record]:
    """Chronological split. Fit on held-in, report on held-out, never both."""
    ordered = sorted(records, key=lambda r: r.get("ts", 0.0))
    midpoint = len(ordered) // 2
    match split:
        case "held-in":
            return ordered[:midpoint]
        case "held-out":
            return ordered[midpoint:]
        case "all":
            return ordered
        case _:
            raise ValueError(f"split must be held-in, held-out or all, got {split!r}")


def backtest(
    records: Sequence[Record],
    split: str = "held-out",
    fee: float = 0.01,
    slippage: float = 0.03,
    alpha: float = 0.05,
    iterations: int = 2_000,
    seed: int = 7,
) -> dict:
    """Compare the confirmed set against random entry from the same universe.

    A permutation test, because the sample is small, the returns are skewed, and
    a t-test would flatter the desk.
    """
    sample = split_records(records, split)
    confirmed = [
        net_return_pct(float(r["return_pct"]), fee, slippage) for r in sample if r.get("confirmed")
    ]
    baseline = [net_return_pct(float(r["return_pct"]), fee, slippage) for r in sample]
    friction = round_trip(fee, slippage)

    result: dict[str, Any] = {
        "split": split,
        "n_records": len(sample),
        "n_confirmed": len(confirmed),
        "n_baseline": len(baseline),
        "breakeven_move_pct": friction["breakeven_move_pct"],
        "mean_confirmed_net_pct": _mean(confirmed),
        "mean_baseline_net_pct": _mean(baseline),
        "alpha": alpha,
    }
    result["difference_pct"] = result["mean_confirmed_net_pct"] - result["mean_baseline_net_pct"]

    if len(confirmed) < 2 or len(baseline) - len(confirmed) < 2:
        result["p_value"] = None
        result["verdict"] = "insufficient data"
        result["note"] = (
            "Not enough confirmed observations to test anything. "
            f"Detecting a 55% vs 50% edge takes {trades_needed(0.55, 0.50)} observations."
        )
        return result

    rng = random.Random(seed)
    observed = abs(result["difference_pct"])
    labels = [bool(r.get("confirmed")) for r in sample]
    values = baseline
    hits = 0
    for _ in range(iterations):
        rng.shuffle(labels)
        shuffled = [value for value, flag in zip(values, labels, strict=True) if flag]
        difference = abs(_mean(shuffled) - _mean(values))
        if difference >= observed:
            hits += 1
    p_value = (hits + 1) / (iterations + 1)

    result["p_value"] = p_value
    result["verdict"] = (
        "no significant difference from random entry"
        if p_value >= alpha
        else "difference from random entry survives this test"
    )
    result["note"] = (
        "A p-value below alpha on one split is a reason to look harder, not a reason to "
        "trade. Re-run on a different period before believing it."
        if p_value < alpha
        else "This is the expected result. The desk is a research tool, not an edge."
    )
    return result


def render(result: dict) -> str:
    lines = [
        f"split                  {result['split']}",
        f"records                {result['n_records']}",
        f"confirmed              {result['n_confirmed']}",
        f"breakeven move         {result['breakeven_move_pct']:.2f}%  (fees + slippage, both ways)",
        f"mean net, confirmed    {result['mean_confirmed_net_pct']:.2f}%",
        f"mean net, random entry {result['mean_baseline_net_pct']:.2f}%",
        f"difference             {result['difference_pct']:.2f}pp",
        f"p-value                {result['p_value'] if result['p_value'] is not None else 'n/a'}",
        f"verdict                {result['verdict']}",
        "",
        result["note"],
    ]
    return "\n".join(lines)


def synthetic_records(n: int = 200, seed: int = 11, edge_pct: float = 0.0) -> list[Record]:
    """A demo dataset with no edge by default, so `desk backtest` has something to chew.

    Returns are drawn from the same fat-tailed distribution for confirmed and
    unconfirmed leads: mostly losses, a rare large winner. Set `edge_pct` above 0
    to see what an edge would have to look like before the test could see it.
    """
    rng = random.Random(seed)
    records: list[Record] = []
    for i in range(n):
        confirmed = rng.random() < 0.25
        base = rng.choice([-100.0, -80.0, -60.0, -40.0, -20.0, -5.0, 10.0, 40.0, 300.0])
        jitter = rng.gauss(0.0, 15.0)
        records.append(
            {
                "lead_id": f"{i + 1:03d}",
                "ts": float(i),
                "confirmed": confirmed,
                "return_pct": base + jitter + (edge_pct if confirmed else 0.0),
            }
        )
    return records


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0
