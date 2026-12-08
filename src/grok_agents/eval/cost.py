# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Round-trip friction. The hurdle any claimed edge has to clear first.

Fees and slippage are paid twice, once on the way in and once on the way out,
and they are paid on certainty while the edge is paid on probability. This
module exists so that "the desk found something" can be compared against the
only number that is not in dispute.

Nothing here executes anything. It is arithmetic about a hypothetical round
trip a human might or might not make elsewhere.
"""

from __future__ import annotations


def round_trip(fee: float, slippage: float) -> dict:
    """Cost of a full in-and-out cycle, as fractions (0.01 == 1%).

        round_trip(0.01, 0.03)["breakeven_move_pct"] -> 8.33

    Entry costs `fee + slippage` above mid, exit gives up the same below it, so
    the position starts at (1-c)/(1+c) of its notional and the price has to move
    (1+c)/(1-c) - 1 just to get back to flat.
    """
    if fee < 0 or slippage < 0:
        raise ValueError("fee and slippage are costs; they cannot be negative")
    cost_per_side = fee + slippage
    if cost_per_side >= 1.0:
        raise ValueError("cost per side >= 100%: there is nothing left to model")

    kept = (1.0 - cost_per_side) / (1.0 + cost_per_side)
    return {
        "fee": fee,
        "slippage": slippage,
        "cost_per_side": cost_per_side,
        "cost_per_side_pct": cost_per_side * 100.0,
        "loss_pct": (1.0 - kept) * 100.0,
        "breakeven_move_pct": (1.0 / kept - 1.0) * 100.0,
    }


def edge_after_costs(win_rate: float, win_pct: float, loss_pct: float, cost_pct: float) -> float:
    """Expected move per round trip, in percent, after friction is paid twice.

    Negative is the normal answer. That is the point of printing it.
    """
    if not (0.0 <= win_rate <= 1.0):
        raise ValueError(f"win_rate must be between 0 and 1, got {win_rate!r}")
    gross = win_rate * win_pct - (1.0 - win_rate) * loss_pct
    return gross - cost_pct
