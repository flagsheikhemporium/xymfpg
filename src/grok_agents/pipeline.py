"""The router. Roles emit messages; this module decides what runs next.

Nothing here knows how to audit a token or read a feed. It knows the order
(scout -> auditor -> (flow, social) -> reporter), it knows a REJECT is terminal,
that a confirmer stage passes on a majority, and that every message reaches the
ledger before the next stage sees it.

A stage may seat more than one confirmer -- `desk[Stage.FLOW]` is a list. Those
seats run against the same lead and vote; they are colleagues, not a committee
of one, and `eval.correlation` is there to say what their votes are worth.

Kept out of funnel.py so that funnel.py stays importable by the roles.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from .funnel import FunnelReport, assert_can_run, funnel, stage_confirmed
from .log import log_message
from .models import Lead, Message, Stage, Verdict
from .roles.auditor import Auditor
from .roles.base import Context
from .roles.flow import FlowAnalyst
from .roles.reporter import Reporter
from .roles.scout import Scout, _sequential_ids
from .roles.social import SocialAnalyst
from .store import Store

Emit = Callable[[Message], None]


def build_desk(next_id: Callable[[], str] | None = None) -> dict[str, Any]:
    """The default solo desk: one seat per stage."""
    return {
        "scout": Scout(next_id=next_id),
        "auditor": Auditor(),
        "reporter": Reporter(),
        Stage.FLOW: [FlowAnalyst()],
        Stage.SOCIAL: [SocialAnalyst()],
    }


def _confirmers(desk: Mapping[str, Any], stage: Stage) -> Sequence[Any]:
    seats = desk[stage]
    return seats if isinstance(seats, list | tuple) else [seats]


class _Walk:
    """One lead's journey through the route. Holds what the next stage may see."""

    def __init__(
        self,
        lead: Lead,
        scan: Message,
        sources: Mapping[str, Any],
        now: float,
    ) -> None:
        self.lead = lead
        self.messages: list[Message] = [scan]
        self.done: list[Stage] = [Stage.SCAN]
        self.verdict: Verdict | None = None
        self.sources = sources
        self.now = now

    def _context(self) -> Context:
        return Context(
            lead=self.lead,
            messages=tuple(self.messages),
            sources=self.sources,
            now=self.now,
        )

    def step(self, stage: Stage, roles: Sequence[Any], emit: Emit) -> list[Message]:
        assert_can_run(stage, self.done, self.verdict)
        produced: list[Message] = []
        for role in roles:
            # every seat sees the same thread state: colleagues, not a relay race
            context = self._context()
            for message in role.run(context):
                emit(message)
                produced.append(message)
        for message in produced:
            self.messages.append(message)
            self.done.append(message.stage)
        return produced


def _route_lead(walk: _Walk, desk: Mapping[str, Any], emit: Emit) -> None:
    """scout -> auditor -> (flow, social) -> reporter, with the two exits."""
    (audit,) = walk.step(Stage.AUDIT, [desk["auditor"]], emit)
    walk.verdict = Verdict(audit.payload["verdict"])
    if walk.verdict is Verdict.REJECT:
        return  # a REJECT is terminal: no confirmer runs, no brief is written

    for stage in (Stage.FLOW, Stage.SOCIAL):
        votes = [
            bool(message.payload.get("confirmed"))
            for message in walk.step(stage, _confirmers(desk, stage), emit)
        ]
        if not stage_confirmed(votes):
            return  # stays in the ledger; `desk report --lead` renders it on request

    walk.step(Stage.REPORT, [desk["reporter"]], emit)


def run_cycle(
    store: Store,
    sources: Mapping[str, Any],
    limit: int = 50,
    desk: Mapping[str, Any] | None = None,
    clock: Callable[[], float] = time.time,
    verbose: bool = True,
    team: str = "",
) -> FunnelReport:
    """One discovery cycle, start to finish. Returns the funnel for this window.

    `team` stamps every lead and message on the way to the ledger. A solo desk
    leaves it empty; a league gives each desk its own code, and that stamp is
    what `store.load_messages(team=...)` uses to keep the desks blind to one
    another.
    """
    now = clock()
    if desk is None:
        start_id = sum(1 for _ in store.iter_leads(team=team)) + 1
        desk = build_desk(next_id=_sequential_ids(start_id))
    emitted: list[Message] = []

    def emit(message: Message) -> None:
        stamped = message.model_copy(update={"team": team}) if team else message
        store.append_message(stamped)
        emitted.append(stamped)
        if verbose:
            log_message(stamped)

    scan_messages = desk["scout"].run(Context(sources=sources, params={"limit": limit}, now=now))
    walks: list[_Walk] = []
    for message in scan_messages:
        lead = Lead(**{**message.payload, "team": team})
        store.save_lead(lead)
        stamped = message.model_copy(update={"team": team, "payload": lead.model_dump(mode="json")})
        emit(stamped)
        walks.append(_Walk(lead, emitted[-1], sources, now))

    for walk in walks:
        _route_lead(walk, desk, emit)

    return funnel(emitted)
