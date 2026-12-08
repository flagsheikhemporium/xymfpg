# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Statistical power. How long before "it works" stops being a story.

A desk with a real 55% hit rate against a 50% break-even still needs hundreds of
independent observations before that difference separates from noise. Until then
a good month and a lucky month look identical, which is why this module is in the
repo and not in a footnote.
"""

from __future__ import annotations

#: Two-sided z at common alphas, and z for common power levels. Tabulated on
#: purpose: these are the textbook values, so the output matches what a reader
#: gets from a table or from statsmodels without pulling in scipy.
Z_ALPHA_TWO_SIDED = {0.10: 1.64, 0.05: 1.96, 0.01: 2.58}
Z_POWER = {0.80: 0.84, 0.90: 1.28, 0.95: 1.64}


def trades_needed(
    p_true: float,
    p_breakeven: float,
    alpha: float = 0.05,
    power: float = 0.80,
) -> int:
    """Observations needed to show p_true differs from p_breakeven.

        trades_needed(0.55, 0.50) -> 776

    One-sample proportion test, normal approximation, variance taken under the
    alternative:  n = (z_alpha + z_beta)^2 * p(1-p) / (p - p0)^2.
    """
    for name, value in (("p_true", p_true), ("p_breakeven", p_breakeven)):
        if not (0.0 < value < 1.0):
            raise ValueError(f"{name} must be strictly between 0 and 1, got {value!r}")
    if p_true == p_breakeven:
        raise ValueError("p_true equals p_breakeven: there is no effect to detect")
    try:
        z_alpha = Z_ALPHA_TWO_SIDED[alpha]
        z_beta = Z_POWER[power]
    except KeyError as exc:
        raise ValueError(
            f"tabulated values only: alpha in {sorted(Z_ALPHA_TWO_SIDED)}, "
            f"power in {sorted(Z_POWER)}"
        ) from exc

    delta = abs(p_true - p_breakeven)
    n = (z_alpha + z_beta) ** 2 * p_true * (1.0 - p_true) / delta**2
    return round(n)


def detectable_effect(
    n: int, p_breakeven: float, alpha: float = 0.05, power: float = 0.80
) -> float:
    """The smallest hit rate this many observations could distinguish from break-even."""
    if n < 1:
        raise ValueError(f"n must be at least 1, got {n!r}")
    z_alpha = Z_ALPHA_TWO_SIDED[alpha]
    z_beta = Z_POWER[power]
    variance = p_breakeven * (1.0 - p_breakeven)
    return p_breakeven + (z_alpha + z_beta) * (variance / n) ** 0.5
