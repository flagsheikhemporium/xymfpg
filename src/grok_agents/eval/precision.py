# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Base-rate arithmetic. The reason this desk does not trade.

The measured graduation rate on pump.fun is 0.63% (Marino et al., 2026,
n=655,770). Run a verifier over 1,000 candidates at TPR 0.90 / FPR 0.05 and the
confirmed set is about 10% real. Nine of every ten confirmations are false, and
no amount of agent orchestration moves that number: it is set by the base rate,
not by the filter.
"""

from __future__ import annotations


def _check_probability(name: str, value: float, *, exclusive: bool = False) -> float:
    low, high = (0.0, 1.0)
    if exclusive and not (low < value < high):
        raise ValueError(f"{name} must be strictly between 0 and 1, got {value!r}")
    if not exclusive and not (low <= value <= high):
        raise ValueError(f"{name} must be between 0 and 1, got {value!r}")
    return float(value)


def confirmed_precision(
    n_candidates: int,
    base_rate: float,
    tpr: float,
    fpr: float,
) -> dict:
    """What actually lands in the confirmed set at a given base rate.

    Returns the full confusion picture, not just the headline, because the
    headline is the part people quote and the counts are the part that makes
    it land:

        confirmed_precision(1000, 0.0063, 0.90, 0.05)["precision"] -> 0.102

    Args:
        n_candidates: how many leads the filter sees in the window.
        base_rate: share of those candidates that are genuinely good.
        tpr: true positive rate of the verifier (sensitivity).
        fpr: false positive rate of the verifier (1 - specificity).
    """
    if n_candidates <= 0:
        raise ValueError(f"n_candidates must be positive, got {n_candidates!r}")
    base_rate = _check_probability("base_rate", base_rate)
    tpr = _check_probability("tpr", tpr)
    fpr = _check_probability("fpr", fpr)

    positives = n_candidates * base_rate
    negatives = n_candidates - positives
    true_positives = positives * tpr
    false_positives = negatives * fpr
    false_negatives = positives - true_positives
    confirmed = true_positives + false_positives
    precision = true_positives / confirmed if confirmed else 0.0

    return {
        "n_candidates": n_candidates,
        "base_rate": base_rate,
        "tpr": tpr,
        "fpr": fpr,
        "real": positives,
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "confirmed": confirmed,
        "precision": precision,
        "lift": (precision / base_rate) if base_rate else float("inf"),
    }


def required_base_rate(target_precision: float, tpr: float, fpr: float) -> float:
    """Inverse: what base rate is needed to reach target precision.

    Use it to show that narrowing the universe beats tuning the filter. At
    TPR 0.90 / FPR 0.05, a 50% confirmed set needs a base rate of ~5.3% -- an
    eightfold better universe than pump.fun's 0.63%, which is a sourcing
    problem, not a modelling one.
    """
    target_precision = _check_probability("target_precision", target_precision, exclusive=True)
    tpr = _check_probability("tpr", tpr)
    fpr = _check_probability("fpr", fpr)
    if tpr <= 0:
        raise ValueError("a verifier with tpr = 0 confirms nothing real, at any base rate")

    denominator = tpr * (1.0 - target_precision) + target_precision * fpr
    return (target_precision * fpr) / denominator
