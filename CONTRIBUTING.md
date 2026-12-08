# Contributing

Bug reports, sources, roles, and evaluation work are all welcome. One rule comes
before every other.

## The one rule

**Pull requests that add order execution, transaction signing, or private key
handling are closed without discussion.** So are wallet connections, exchange
credentials with trading scope, position sizing, buy/sell recommendations, and
"just behind a flag" versions of any of them.

This is not a roadmap item that has not happened yet. It is the architecture. The
reasoning is in [CLAUDE.md](CLAUDE.md) and reproducible with `desk eval`: at a
0.63% base rate a 0.90/0.05 verifier yields ~10% precision, so there is no signal
to automate. A desk that hands a human a sourced document is useful; the same
desk with an execution path is a liability with better logging.

`tests/test_boundary.py` enforces this mechanically. If your change makes that
file fail, the change is out of scope — deleting the test is not the fix.

## Everything else

- Python 3.11+. Type hints everywhere, pydantic for anything crossing a module
  boundary.
- `ruff check .` clean, `pytest -q` green. CI runs both on 3.11 and 3.12.
- Every role needs a test with a synthetic lead that **must be rejected**. Happy
  path only is not a test suite.
- Every network call goes through `sources/`, with a cache and a rate limit. No
  new HTTP verb: `get` is the only one.
- No secrets in code, in logs, or in fixtures. Environment variables only, and
  read-only keys at that.
- Numbers quoted in the README and the article are pinned in `tests/test_eval.py`.
  If you change the maths, change the tests and say why in the PR.
- Teams are scored on research quality only. A scoreboard column that is a return,
  a P&L or a simulated fill is the boundary again, and `tests/test_league.py`
  rejects it.

## Good first contributions

- A real `sources/chain.py` or `sources/market.py` implementation mapped onto the
  documented field names.
- A new confirmer role — with an honest estimate of how correlated it is with the
  ones already there (`eval/correlation.py`).
- A new team thesis in `teams.STYLES`: it has to actually disagree with the four
  that exist, and `desk league` has to show it disagreeing (a style that lands on
  the same confirmed set is a clone, and the agreement number will say so).
- Outcome data for `desk backtest`, so the "no significant difference" verdict is
  tested against something real.


---

📡 free trading signals — daily picks → [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
