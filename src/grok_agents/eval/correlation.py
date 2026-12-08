# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Correlated confirmers. Why three agents are not three opinions.

Independent votes average out error. Agents reading the same feed, at the same
minute, through the same model do not vote independently -- they mostly repeat
each other, and the desk's apparent redundancy is smaller than its headcount.
"""

from __future__ import annotations


def effective_votes(n: int, rho: float) -> float:
    """N_eff = N / (1 + (N-1)*rho).

    Confirmers looking at the same input correlate; three agents at rho=0.9 are
    worth ~1.2 independent votes.
    """
    if n < 1:
        raise ValueError(f"n must be at least 1, got {n!r}")
    if not (0.0 <= rho <= 1.0):
        raise ValueError(f"rho must be between 0 and 1, got {rho!r}")
    return n / (1.0 + (n - 1) * rho)


def wasted_votes(n: int, rho: float) -> float:
    """How many of the N confirmers are, statistically, saying nothing new."""
    return n - effective_votes(n, rho)


def rho_for_effective(n: int, target: float) -> float:
    """The correlation at which N agents collapse to `target` effective votes.

    Useful for the inverse argument: to get 2 real votes out of 5 agents, their
    error correlation has to be under 0.375 -- which is a claim about the
    sources they read, and one you have to actually measure.
    """
    if n < 2:
        raise ValueError("correlation is only meaningful for n >= 2")
    if not (1.0 <= target <= n):
        raise ValueError(f"target must be between 1 and n={n}, got {target!r}")
    return (n / target - 1.0) / (n - 1)
