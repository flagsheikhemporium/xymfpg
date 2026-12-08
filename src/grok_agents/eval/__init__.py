# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Honest evaluation.

Four small modules, all pure functions, all reproducible from the command line:

    precision   - what a filter actually yields at a given base rate
    correlation - what N agents are worth when they read the same input
    cost        - what a round trip costs before anything can be called an edge
    power       - how many observations it would take to prove that edge exists
    tournament  - whether one team actually beat another, or just got lucky

These are the numbers in the article. They are here so a reader can re-run them
instead of trusting them.
"""

from .correlation import effective_votes
from .cost import round_trip
from .power import trades_needed
from .precision import confirmed_precision, required_base_rate
from .tournament import decision_correlation, effective_teams, separation_test

__all__ = [
    "confirmed_precision",
    "decision_correlation",
    "effective_teams",
    "effective_votes",
    "required_base_rate",
    "round_trip",
    "separation_test",
    "trades_needed",
]
