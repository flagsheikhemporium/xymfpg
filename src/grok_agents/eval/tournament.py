# free signals: https://194-242-56-10.sslip.io/m/gh
"""Scoring a league without fooling yourself.

Three questions, in the order that matters:

1. Did these teams actually decide differently, or are they one team wearing
   four hats? `decision_correlation` measures it from what they confirmed;
   `effective_teams` turns that into the number of independent desks you really
   ran. Four teams at rho 0.9 are worth about 1.3.
2. Is the gap between first and second place bigger than noise?
   `separation_test` is a permutation test on two proportions, and it is
   allowed -- expected, even -- to say no.
3. If it says no, how much more evidence would it take? `confirmations_needed`
   answers in the only currency that counts: more confirmed leads.

Nothing here scores money. Teams are ranked on precision and recall against a
labelled universe, and a leaderboard sorted by returns would be the same
boundary violation as an order router.
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from itertools import combinations
from math import sqrt

from .correlation import effective_votes
from .power import trades_needed


def decision_correlation(decisions: Mapping[str, Mapping[str, bool]]) -> float | None:
    """Mean pairwise phi over the candidates two teams both looked at.

    phi is the correlation coefficient for two binary variables. 1.0 means the
    teams made identical calls, 0.0 means their calls are unrelated, and None
    means there was not enough overlap to say anything -- which is itself worth
    printing rather than hiding behind a 0.
    """
    codes = sorted(decisions)
    scores: list[float] = []
    for left, right in combinations(codes, 2):
        shared = set(decisions[left]) & set(decisions[right])
        if len(shared) < 2:
            continue
        n11 = sum(1 for a in shared if decisions[left][a] and decisions[right][a])
        n10 = sum(1 for a in shared if decisions[left][a] and not decisions[right][a])
        n01 = sum(1 for a in shared if not decisions[left][a] and decisions[right][a])
        n00 = len(shared) - n11 - n10 - n01
        denominator = sqrt((n11 + n10) * (n01 + n00) * (n11 + n01) * (n10 + n00))
        if denominator == 0:
            # one of the teams said the same thing about everything: no variance,
            # so phi is undefined. Fall back to plain agreement.
            scores.append(1.0 if n10 + n01 == 0 else 0.0)
            continue
        scores.append((n11 * n00 - n10 * n01) / denominator)
    if not scores:
        return None
    return sum(scores) / len(scores)


def effective_teams(n: int, rho: float | None) -> float | None:
    """How many independent desks `n` correlated teams are actually worth."""
    if rho is None:
        return None
    return effective_votes(n, max(0.0, min(rho, 1.0)))


def separation_test(
    a_hits: int,
    a_n: int,
    b_hits: int,
    b_n: int,
    iterations: int = 5_000,
    seed: int = 13,
) -> dict:
    """Permutation test on two precisions. Returns the gap and its p-value.

    Small samples, bounded outcomes and a base rate near zero: a chi-square here
    would flatter whoever got lucky. Shuffling the pooled hits is honest and
    costs nothing at this scale.
    """
    if a_n < 1 or b_n < 1:
        return {
            "a_precision": _rate(a_hits, a_n),
            "b_precision": _rate(b_hits, b_n),
            "difference": 0.0,
            "p_value": None,
            "separated": False,
            "note": "one of the teams confirmed nothing; there is nothing to compare",
        }

    observed = abs(_rate(a_hits, a_n) - _rate(b_hits, b_n))
    pool = [True] * (a_hits + b_hits) + [False] * ((a_n - a_hits) + (b_n - b_hits))
    rng = random.Random(seed)
    hits = 0
    for _ in range(iterations):
        rng.shuffle(pool)
        left = pool[:a_n]
        right = pool[a_n:]
        difference = abs(_rate(sum(left), len(left)) - _rate(sum(right), len(right)))
        if difference >= observed:
            hits += 1
    p_value = (hits + 1) / (iterations + 1)
    return {
        "a_precision": _rate(a_hits, a_n),
        "b_precision": _rate(b_hits, b_n),
        "difference": observed,
        "p_value": p_value,
        "separated": p_value < 0.05,
        "note": (
            "the gap survives a permutation test on this sample; re-run on another "
            "universe before believing it"
            if p_value < 0.05
            else "the gap is within noise: these teams have not been shown to differ"
        ),
    }


def confirmations_needed(better: float, worse: float) -> int | None:
    """How many confirmed leads it would take to prove that gap is real.

    Same normal approximation as eval.power, phrased in the league's units.
    Returns None when the two precisions are identical or degenerate.
    """
    top, bottom = max(better, worse), min(better, worse)
    if not (0.0 < bottom < top < 1.0):
        return None
    return trades_needed(top, bottom)


def ranking_verdict(rows: Sequence[Mapping[str, object]], alpha: float = 0.05) -> dict:
    """Compare the top two rows and refuse to crown anyone on noise."""
    if len(rows) < 2:
        return {"verdict": "one team ran; there is no league to judge", "separated": False}
    first, second = rows[0], rows[1]
    test = separation_test(
        int(first["true_positives"]),
        int(first["confirmed"]),
        int(second["true_positives"]),
        int(second["confirmed"]),
    )
    needed = confirmations_needed(float(first["precision"]), float(second["precision"]))
    if test["p_value"] is None:
        verdict = f"{first['code']} leads on counts, but the sample cannot support a ranking"
    elif test["separated"]:
        verdict = f"{first['code']} separates from {second['code']} (p={test['p_value']:.3f})"
    else:
        verdict = (
            f"no significant separation between {first['code']} and {second['code']} "
            f"(p={test['p_value']:.3f}); the ranking is provisional"
        )
    return {
        **test,
        "alpha": alpha,
        "verdict": verdict,
        "confirmations_needed": needed,
    }


def _rate(hits: int, total: int) -> float:
    return hits / total if total else 0.0
