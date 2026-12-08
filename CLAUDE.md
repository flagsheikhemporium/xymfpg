# grok-agents

Reference implementation of a multi-agent research desk for crypto markets. Companion repo to the article "An Agent Trading Desk: What This Architecture Actually Does, and What It Mathematically Cannot".

## What this project is

A desk of specialized agents that scan, verify, thread, and report on market leads, with full observability over its own funnel.

## What this project is NOT, and will never become

This is the core architectural constraint. Do not relax it, do not add it as a flag, do not accept an issue asking for it.

- It does **NOT** place orders, sign transactions, or connect a wallet.
- It does **NOT** hold private keys, seed phrases, or exchange API secrets with trading scope. Read-only keys only.
- It does **NOT** produce buy/sell recommendations or position sizes.
- It does **NOT** auto-execute anything irreversible.

The output of this system is a threaded, sourced, scored research report. A human reads it and decides. That boundary is the product, not a limitation.

Rationale: the measured graduation rate on pump.fun is 0.63% (Marino et al., 2026, n=655,770). At that base rate a verifier with TPR 0.90 and FPR 0.05 yields ~10% precision on its confirmed set. There is no signal to automate. The desk exists to make research cheap and auditable, not to trade.

Teams and leagues do not create an exception. Desks compete on **research
quality** -- precision, recall, originality, cost per confirmation against a
labelled universe -- never on returns, simulated fills, or P&L. A leaderboard
ranked on money would need a way to make money, which is the same violation as an
order router wearing a scoreboard.

If a task would cross this line, stop and say so instead of implementing it.

## Stack

- Python 3.11+
- `httpx` for HTTP, `pydantic` for schemas, `pytest` for tests
- SQLite via stdlib `sqlite3` for state, no ORM
- No trading libraries. No wallet libraries. If a dependency can sign a transaction, it does not belong here.

## Layout

```
grok-agents/
  pyproject.toml
  README.md
  CLAUDE.md
  CONTRIBUTING.md
  LICENSE
  .env.example
  src/grok_agents/
    __init__.py
    models.py         # pydantic schemas: Lead, Message, Clearance, Confirmation, Brief
    thread.py         # lead IDs, the message ledger, address consistency checks
    funnel.py         # route + counters: scanned -> cleared -> confirmed -> reported
    pipeline.py       # the router: roles emit messages, this decides what runs next
    teams.py          # rosters, per-team lead namespaces, isolation checks
    league.py         # run teams concurrently, score them, refuse to crown on noise
    log.py            # one JSON line per message, keyed by lead_id
    roles/
      __init__.py
      base.py         # Role protocol: charter, boundary, run()
      scout.py        # discovery: emits Leads
      auditor.py      # on-chain checks: emits Clearance (CLEAR | REJECT)
      flow.py         # holder/wallet distribution: emits Confirmation
      social.py       # social velocity: emits Confirmation
      reporter.py     # assembles the human-facing brief
    sources/
      __init__.py
      base.py         # Source protocol, rate limiting, caching, no write path
      chain.py        # public RPC reads, read-only (stub + fixture-backed stub)
      market.py       # public market data, read-only (stub + fixture-backed stub)
      synthetic.py    # a labelled universe with planted truth and impostors
      fixtures/       # synthetic public-shaped data; never a credential
    eval/
      __init__.py
      precision.py    # confirmed_precision, required_base_rate
      correlation.py  # N_eff under error correlation
      cost.py         # round-trip friction, the hurdle before any edge
      power.py        # how many observations an edge would take to prove
      tournament.py   # did team A beat team B, or get lucky? measured agreement
      backtest.py     # held-in / held-out split, fee-aware, random baseline
    store.py          # sqlite: leads, messages
    cli.py            # scan | report | funnel | eval | backtest | teams | league | scoreboard
  tests/              # incl. test_boundary.py: the constraint above, enforced
```

## Core concepts to implement

### 1. The lead thread

Every artifact carries `lead_id`. The contract address is repeated in every message about that lead. `thread.py` must expose:

```python
def assert_address_consistent(lead_id: str) -> None:
    """Raise if any message in this thread carries a different address.
    A one-character difference is the most expensive failure in this stack;
    catch it by comparison, not by a human eye."""
```

This check runs before any report is emitted. Non-negotiable.

### 2. Role charters with a boundary

Every role declares three things, and the boundary is mandatory:

```python
class Role(Protocol):
    name: str
    owns: str        # what this role is responsible for
    good: str        # what a good output looks like
    boundary: str    # what it must never do

    def run(self, ctx: Context) -> list[Message]: ...
```

Roles never call each other directly. They emit messages; the pipeline routes. Enforce the handoff order in `funnel.py`: scout -> auditor -> (flow, social) -> reporter. A stage cannot be skipped. A REJECT is terminal.

### 3. The funnel as the health metric

`funnel.py` computes, per window:

```
scanned, cleared, confirmed, reported
clear_rate    = cleared / scanned
confirm_rate  = confirmed / cleared
top_reject_reasons: list[tuple[str, int]]
```

Read the funnel before reading anything else. 300 scans producing 2 clears means the scout is shovelling noise. 40 clears producing 1 confirm means the scout and the confirmers disagree about what a good setup is.

### 4. Teams compete, they do not collaborate

`teams.py` splits N agents into M independent desks. Each desk fills five core
seats (scout, auditor, flow, social, reporter); spare seats become extra
confirmers. Each desk gets its own thesis, its own lead-id namespace (`A-001`)
and its own slice of the ledger.

Isolation is the load-bearing property, not a nicety:

```python
def assert_team_isolated(messages: list[Message], spec: TeamSpec) -> None:
    """Raise if a team's slice of the ledger contains anyone else's work."""
```

Teams never exchange messages, never vote in each other's confirmations, and
never see another desk's verdict on the same address. Four teams sharing state
are one team with extra latency, and their agreement would be an artefact. Run
them concurrently (`league.run_league`, threads -- the work is I/O bound), then
score them.

Scoring rules, in order of importance:

* rank by **precision** on a labelled universe, with recall and messages per
  confirmation beside it;
* put the top-two gap through `eval.tournament.separation_test` and print
  "provisional" whenever it cannot separate them -- which is the normal case;
* **measure** the agreement between desks and report `effective_teams`, so
  headcount never gets mistaken for evidence;
* against a real ledger there are no labels, so `scoreboard` reports funnels and
  overlap and says plainly that precision is unknown. A number nobody can check
  is worse than a blank.

5. Honest evaluation

`eval/precision.py`:

```python
def confirmed_precision(n_candidates: int, base_rate: float,
                        tpr: float, fpr: float) -> dict:
    """What actually lands in the confirmed set at a given base rate."""

def required_base_rate(target_precision: float, tpr: float,
                       fpr: float) -> float:
    """Inverse: what base rate is needed to reach target precision.
    Use it to show that narrowing the universe beats tuning the filter."""
```

`eval/correlation.py`:

```python
def effective_votes(n: int, rho: float) -> float:
    """N_eff = N / (1 + (N-1)*rho). Confirmers looking at the same input
    correlate; three agents at rho=0.9 are worth ~1.2 independent votes."""
```

`eval/backtest.py`: given historical leads and outcomes, report whether the desk's confirmed set beats a random-entry baseline after fees, on a held-out split. It must be able to return "no significant difference" and that must be treated as the expected result, not a bug.

### 6. Sources are read-only by construction

`sources/base.py` exposes only GET-style reads with caching and rate limits. There is no write path. Do not add signing, do not add key management beyond read-only API keys stored in env vars and never logged.

## Conventions

- Type hints everywhere; pydantic models for anything crossing a boundary.
- No secrets in code, in logs, or in test fixtures. Env vars only.
- Every network call goes through `sources/` with a cache and a rate limit.
- Structured logging: one JSON line per message, keyed by `lead_id`.
- Tests: every role gets a test with a synthetic lead that must be REJECTED. If your fixtures only cover the happy path, you have tested nothing.

## Commands

```
desk scan --limit 50        # run a discovery cycle, write leads to store
desk report --lead 047      # assemble the human brief for one lead
desk funnel --days 7        # funnel counters and top reject reasons
desk eval --base-rate 0.0063 --tpr 0.9 --fpr 0.05
desk backtest --split held-out
desk teams --agents 20 --teams 4        # rosters and theses
desk league --agents 20 --teams 4       # competing desks over one labelled universe
desk scoreboard --days 7                # per-team funnels from a live ledger
```

## Build order

1. `models.py`, `store.py`, `thread.py` with the address consistency test.
2. `roles/base.py` + `scout.py` + `auditor.py`, wired through `funnel.py`. Stop here and confirm the funnel counters look sane on real data.
3. `eval/precision.py` and `correlation.py`, with tests reproducing the numbers from the article.
4. `flow.py`, `social.py`, `reporter.py`.
5. `backtest.py` last, and expect it to reject most hypotheses.
6. `teams.py` + `league.py` on top, once a single desk is trustworthy. A league
   of untrustworthy desks just produces four times the noise, ranked.

## README must state, above the fold

That this desk does not trade, does not hold keys, and why: the base-rate math, with the numbers reproducible via `desk eval`. Anyone arriving from a "build a sniper bot" search should understand within ten seconds that this is a different thing, on purpose.
