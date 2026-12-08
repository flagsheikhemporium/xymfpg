# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Teams: several desks running the same universe without seeing each other.

A team is a complete desk -- its own scout, auditor, confirmers and reporter --
with its own thesis about what a good lead looks like, its own lead-id
namespace, and its own slice of the ledger. Teams do not exchange messages, do
not read each other's threads, and do not vote in each other's confirmations.
That is the point: four teams that share state are one team with extra latency,
and their agreement would tell you nothing.

    compose_teams(20, 4)   -> 4 desks of 5 agents each
    compose_teams(28, 4)   -> 4 desks of 7: the extra seats become confirmers

What they compete on is research quality on a labelled universe -- precision,
recall, cost per confirmation, and how much of what they found nobody else did.
They do not compete on returns. There is no P&L in this package and a scoreboard
that ranked one would be the same boundary violation as an order router.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .models import Stage
from .roles.auditor import Auditor
from .roles.flow import FlowAnalyst
from .roles.reporter import Reporter
from .roles.scout import Scout
from .roles.social import SocialAnalyst

#: The smallest desk that can walk the whole route.
MIN_TEAM_SIZE = 5

#: Seats every desk fills before anyone gets a second confirmer.
CORE_SEATS = ("scout", "auditor", "flow", "social", "reporter")


@dataclass(frozen=True)
class Agent:
    """One seat at one desk. `label` is what shows up in the log."""

    team: str
    role: str
    seat: int

    @property
    def label(self) -> str:
        return f"{self.team}.{self.role}{self.seat if self.seat > 1 else ''}"


@dataclass(frozen=True)
class TeamSpec:
    """A desk: who sits at it, and what it believes a good lead looks like."""

    code: str
    name: str
    thesis: str
    roster: tuple[Agent, ...]
    config: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def size(self) -> int:
        return len(self.roster)

    def seats(self, role: str) -> tuple[Agent, ...]:
        return tuple(agent for agent in self.roster if agent.role == role)

    def next_id(self, start: int = 1) -> Callable[[], str]:
        """Lead ids are namespaced per team: A-001, B-001, ... No collisions, ever."""
        counter = {"n": start}

        def make() -> str:
            value = counter["n"]
            counter["n"] += 1
            return f"{self.code}-{value:03d}"

        return make

    def owns(self, lead_id: str) -> bool:
        return lead_id.startswith(f"{self.code}-")


#: Four theses that actually disagree with each other. A league of clones is a
#: league that learns nothing, so these differ on the axis each one trusts.
STYLES: tuple[dict[str, Any], ...] = (
    {
        "name": "wide-net",
        "thesis": "Recall first: look at everything that is not obviously dead, "
        "and let the auditor do the killing.",
        "config": {
            "scout": {"min_liquidity_usd": 2_000, "max_age_minutes": 2_880, "min_holders": 25},
            "auditor": {"creator_share_limit": 0.25, "min_liquidity_usd": 2_000},
            "flow": {"max_top10_share": 0.50, "max_sniper_share": 0.40, "min_holders": 80},
            "social": {
                "min_unique_authors": 25,
                "max_bot_ratio": 0.55,
                "min_account_age_days": 14,
                "min_velocity": 1.2,
            },
        },
    },
    {
        "name": "gatekeeper",
        "thesis": "Precision first: a lead has to survive a floor on every axis "
        "before it is worth a human minute.",
        "config": {
            "scout": {"min_liquidity_usd": 25_000, "max_age_minutes": 720, "min_holders": 250},
            "auditor": {"creator_share_limit": 0.10, "min_liquidity_usd": 25_000},
            "flow": {"max_top10_share": 0.30, "max_sniper_share": 0.20, "min_holders": 300},
            "social": {
                "min_unique_authors": 60,
                "max_bot_ratio": 0.30,
                "min_account_age_days": 60,
                "min_velocity": 1.8,
            },
        },
    },
    {
        "name": "flow-first",
        "thesis": "The holder table is the only thing that cannot be faked cheaply; "
        "attention is allowed to be thin.",
        "config": {
            "scout": {"min_liquidity_usd": 8_000, "max_age_minutes": 1_440, "min_holders": 120},
            "auditor": {"creator_share_limit": 0.15, "min_liquidity_usd": 8_000},
            "flow": {"max_top10_share": 0.25, "max_sniper_share": 0.15, "min_holders": 250},
            "social": {
                "min_unique_authors": 15,
                "max_bot_ratio": 0.60,
                "min_account_age_days": 7,
                "min_velocity": 1.0,
            },
        },
    },
    {
        "name": "attention-first",
        "thesis": "Real accounts arriving fast is the earliest honest signal; "
        "distribution only has to be non-absurd.",
        "config": {
            "scout": {"min_liquidity_usd": 5_000, "max_age_minutes": 360, "min_holders": 60},
            "auditor": {"creator_share_limit": 0.20, "min_liquidity_usd": 5_000},
            "flow": {"max_top10_share": 0.45, "max_sniper_share": 0.35, "min_holders": 100},
            "social": {
                "min_unique_authors": 80,
                "max_bot_ratio": 0.25,
                "min_account_age_days": 90,
                "min_velocity": 2.5,
            },
        },
    },
    {
        "name": "late-entry",
        "thesis": "Skip the first hour entirely: survivorship is information, "
        "and nothing here is fast enough to front-run anyway.",
        "config": {
            "scout": {"min_liquidity_usd": 15_000, "max_age_minutes": 4_320, "min_holders": 400},
            "auditor": {"creator_share_limit": 0.12, "min_liquidity_usd": 15_000},
            "flow": {"max_top10_share": 0.35, "max_sniper_share": 0.25, "min_holders": 400},
            "social": {
                "min_unique_authors": 40,
                "max_bot_ratio": 0.35,
                "min_account_age_days": 120,
                "min_velocity": 1.1,
            },
        },
    },
    {
        "name": "sceptic",
        "thesis": "Assume the table is bundled and the mentions are bought "
        "until both are ruled out.",
        "config": {
            "scout": {"min_liquidity_usd": 10_000, "max_age_minutes": 1_440, "min_holders": 150},
            "auditor": {"creator_share_limit": 0.08, "min_liquidity_usd": 10_000},
            "flow": {"max_top10_share": 0.22, "max_sniper_share": 0.12, "min_holders": 350},
            "social": {
                "min_unique_authors": 70,
                "max_bot_ratio": 0.20,
                "min_account_age_days": 150,
                "min_velocity": 2.0,
            },
        },
    },
)


class RosterError(ValueError):
    """The requested split cannot be turned into working desks."""


def team_code(index: int) -> str:
    """A, B, ... Z, then AA. Codes are the lead-id prefix, so they stay short."""
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def compose_teams(n_agents: int = 20, n_teams: int = 4) -> list[TeamSpec]:
    """Split `n_agents` seats into `n_teams` independent desks.

    Every desk fills the five core seats first; anything left over becomes an
    extra confirmer, alternating flow and social. 20 agents over 4 teams is four
    minimal desks; 28 over 4 gives each desk two flow and two social confirmers,
    which is also the cheapest way to watch within-team correlation appear.
    """
    if n_teams < 1:
        raise RosterError(f"a league needs at least one team, got {n_teams}")
    if n_agents < n_teams * MIN_TEAM_SIZE:
        raise RosterError(
            f"{n_agents} agents cannot fill {n_teams} desks: each desk needs "
            f"{MIN_TEAM_SIZE} seats (scout, auditor, flow, social, reporter), "
            f"so {n_teams} teams need at least {n_teams * MIN_TEAM_SIZE}."
        )

    sizes = [n_agents // n_teams] * n_teams
    for i in range(n_agents % n_teams):
        sizes[i] += 1

    teams: list[TeamSpec] = []
    for index, size in enumerate(sizes):
        style = STYLES[index % len(STYLES)]
        code = team_code(index)
        generation = index // len(STYLES)
        name = style["name"] if not generation else f"{style['name']}-{generation + 1}"

        roles = list(CORE_SEATS)
        extras = size - MIN_TEAM_SIZE
        for i in range(extras):
            roles.append("flow" if i % 2 == 0 else "social")

        seats: dict[str, int] = {}
        roster: list[Agent] = []
        for role in roles:
            seats[role] = seats.get(role, 0) + 1
            roster.append(Agent(team=code, role=role, seat=seats[role]))

        teams.append(
            TeamSpec(
                code=code,
                name=name,
                thesis=style["thesis"],
                roster=tuple(roster),
                config={key: dict(value) for key, value in style["config"].items()},
            )
        )
    return teams


def build_team_desk(spec: TeamSpec, start_id: int = 1) -> dict[str, Any]:
    """Instantiate one team's roles, keyed by stage.

    Confirmer stages hold a list, because a desk may seat more than one. Extra
    seats get their thresholds nudged per seat, so two confirmers on the same
    stage are near-copies rather than exact ones -- which is what makes the
    measured correlation in the scoreboard an honest number instead of 1.0.
    """
    config = spec.config
    desk: dict[str, Any] = {
        "scout": Scout(next_id=spec.next_id(start_id), **config.get("scout", {})),
        "auditor": Auditor(**config.get("auditor", {})),
        "reporter": Reporter(),
        Stage.FLOW: [],
        Stage.SOCIAL: [],
    }
    for agent in spec.seats("flow"):
        desk[Stage.FLOW].append(FlowAnalyst(**_nudge(config.get("flow", {}), agent.seat)))
    for agent in spec.seats("social"):
        desk[Stage.SOCIAL].append(SocialAnalyst(**_nudge(config.get("social", {}), agent.seat)))
    return desk


def _nudge(config: dict[str, Any], seat: int) -> dict[str, Any]:
    """Seat 1 runs the team's thresholds; seat n runs them 10% tighter each step."""
    if seat <= 1:
        return dict(config)
    factor = 0.9 ** (seat - 1)
    nudged: dict[str, Any] = {}
    for key, value in config.items():
        if key.startswith("max_"):
            nudged[key] = value * factor
        elif key.startswith("min_"):
            scaled = value / factor
            nudged[key] = int(scaled) if isinstance(value, int) else scaled
        else:
            nudged[key] = value
    return nudged


def assert_team_isolated(messages: list[Any], spec: TeamSpec) -> None:
    """Raise if a team's slice of the ledger contains anyone else's work.

    Cheap to run, and the only mechanical guarantee that a league result means
    what it claims: four independent samples, not one sample counted four times.
    """
    for message in messages:
        if message.team != spec.code:
            raise RosterError(
                f"team {spec.code} was handed a message stamped {message.team!r} "
                f"(lead {message.lead_id}); teams must never read each other"
            )
        if not spec.owns(message.lead_id):
            raise RosterError(
                f"team {spec.code} was handed lead {message.lead_id}, which is not in "
                f"its namespace {spec.code}-*"
            )


def render_roster(teams: list[TeamSpec]) -> str:
    """The `desk teams` table."""
    lines = [f"{len(teams)} teams, {sum(team.size for team in teams)} agents", ""]
    for spec in teams:
        composition: dict[str, int] = {}
        for agent in spec.roster:
            composition[agent.role] = composition.get(agent.role, 0) + 1
        seats = " ".join(
            f"{role}x{count}" if count > 1 else role for role, count in composition.items()
        )
        lines.append(f"{spec.code}  {spec.name:<16} {spec.size} agents   {seats}")
        lines.append(f"    {spec.thesis}")
        lines.append(f"    leads: {spec.code}-001 ...")
        lines.append("")
    return "\n".join(lines).rstrip()
