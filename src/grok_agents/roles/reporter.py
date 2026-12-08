# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""The brief. The last stage, and the only artifact a human reads.

Two checks run before a single line is written: the address is compared across
every message in the thread, and the thread is checked for a missing stage.
Both are non-negotiable, both raise rather than warn.

What comes out is a threaded, sourced, scored summary with its own base rate
printed next to it. It contains no recommendation and no size. That is the
product.
"""

from __future__ import annotations

from ..eval.correlation import effective_votes
from ..eval.precision import confirmed_precision
from ..funnel import assert_can_run, stage_confirmed
from ..models import Brief, Confirmation, Message, Stage, Verdict
from ..thread import Thread, assert_address_consistent
from .base import BaseRole, Context

REPORTER_OWNS = "The human-facing brief: what was found, by whom, from which source."
REPORTER_GOOD = (
    "Every claim traceable to a message, the address checked by machine, and the "
    "base rate printed next to the score so nobody reads a confirmation as a promise."
)
REPORTER_BOUNDARY = """WHERE YOU STOP
You summarise the thread. You add no fact that is not already in it.
You never recommend, rate, rank for purchase, or imply a position size.
You never emit a brief on an incomplete thread or an inconsistent address.
You never call another role, and you never place or sign anything.
"""

#: The measured base rate this desk quotes next to every score.
DEFAULT_BASE_RATE = 0.0063


class Reporter(BaseRole):
    name = "reporter"
    owns = REPORTER_OWNS
    good = REPORTER_GOOD
    boundary = REPORTER_BOUNDARY

    def __init__(self, base_rate: float = DEFAULT_BASE_RATE) -> None:
        self.base_rate = base_rate

    def run(self, ctx: Context) -> list[Message]:
        brief = self.build(ctx)
        return [
            Message(
                lead_id=brief.lead_id,
                stage=Stage.REPORT,
                address=brief.address,
                role=self.name,
                payload=brief.model_dump(mode="json"),
                ts=ctx.now,
            )
        ]

    def build(self, ctx: Context) -> Brief:
        lead = ctx.require_lead()
        messages = list(ctx.messages)

        # Non-negotiable, in this order.
        assert_address_consistent(lead.lead_id, messages)
        thread = Thread.from_messages(messages)
        assert_can_run(Stage.REPORT, thread.stages, thread.clearance_verdict())

        audit = _payload(messages, Stage.AUDIT)
        flow = _seats(messages, Stage.FLOW)
        social = _seats(messages, Stage.SOCIAL)

        precision = confirmed_precision(1000, self.base_rate, 0.90, 0.05)["precision"]
        sections: list[tuple[str, str]] = [
            ("lead", f"{lead.lead_id} {lead.symbol or '(no symbol)'} via {lead.source}"),
            ("address", lead.address),
            (
                "clearance",
                f"{audit.get('verdict')} "
                + (f"({audit.get('reason')})" if audit.get("reason") else "no structural defects"),
            ),
            (
                "distribution",
                _confirmer_line(
                    flow,
                    f"top10 {_fmt(flow[0].evidence.get('top10_share'))} "
                    f"holders {_fmt(flow[0].evidence.get('holders'))}",
                ),
            ),
            (
                "attention",
                _confirmer_line(
                    social,
                    f"authors {_fmt(social[0].evidence.get('unique_authors'))} "
                    f"bot_ratio {_fmt(social[0].evidence.get('bot_ratio'))}",
                ),
            ),
            (
                "base rate",
                f"at a {self.base_rate:.2%} base rate, a confirmed lead from a "
                f"0.90/0.05 verifier is right about {precision:.1%} of the time. "
                "Two confirmers reading the same feeds do not change that much; "
                "see desk eval and eval.correlation.",
            ),
            (
                "what this is not",
                "Not a recommendation. No order was placed and none is implied. "
                "The next decision is the reader's, and it is made elsewhere.",
            ),
        ]

        seats = len(flow) + len(social)
        if seats > 2:
            sections.insert(
                -1,
                (
                    "confirmers",
                    f"{seats} seats voted. At rho 0.85 they are worth "
                    f"{effective_votes(seats, 0.85):.2f} independent votes; "
                    "headcount is not evidence.",
                ),
            )

        return Brief(
            lead_id=lead.lead_id,
            address=lead.address,
            symbol=lead.symbol,
            team=lead.team,
            verdict=Verdict(audit.get("verdict", Verdict.REJECT.value)),
            sections=sections,
            sources=sorted({message.role for message in messages}),
            scores={
                "flow": _mean(item.score for item in flow),
                "social": _mean(item.score for item in social),
                "confirmed_precision": precision,
            },
        )


def render(brief: Brief) -> str:
    """Plain text, because a brief that needs a renderer does not get read."""
    width = max(len(label) for label, _ in brief.sections) if brief.sections else 0
    header = f"lead {brief.lead_id}  {brief.symbol}  {brief.verdict.value}"
    if brief.team:
        header += f"  [team {brief.team}]"
    lines = [header, "-" * 72]
    lines += [f"{label:<{width}}  {text}" for label, text in brief.sections]
    lines += ["-" * 72, brief.caveat]
    return "\n".join(lines)


def _payload(messages: list[Message], stage: Stage) -> dict:
    for message in messages:
        if message.stage is stage:
            return message.payload
    raise KeyError(f"no {stage.value} message in this thread")


def _seats(messages: list[Message], stage: Stage) -> list[Confirmation]:
    """Every confirmer that voted at this stage, in seat order."""
    found = [
        Confirmation(**_confirmation_fields(message.payload))
        for message in messages
        if message.stage is stage
    ]
    if not found:
        raise KeyError(f"no {stage.value} message in this thread")
    return found


def _confirmer_line(seats: list[Confirmation], evidence: str) -> str:
    passed = stage_confirmed([seat.confirmed for seat in seats])
    votes = sum(seat.confirmed for seat in seats)
    line = "confirmed " if passed else "not confirmed "
    if len(seats) > 1:
        line += f"{votes}/{len(seats)} seats "
    line += f"score {_mean(seat.score for seat in seats):.2f} {evidence}"
    reasons = sorted({seat.reason for seat in seats if seat.reason})
    if reasons:
        line += f" [{', '.join(reasons)}]"
    return line


def _fmt(value: object) -> str:
    """Two decimals for a ratio, plain for anything else. Raw floats read as noise."""
    if isinstance(value, float):
        return f"{value:.2f}"
    return "n/a" if value is None else str(value)


def _mean(values) -> float:
    items = list(values)
    return round(sum(items) / len(items), 3) if items else 0.0


def _confirmation_fields(payload: dict) -> dict:
    return {
        "confirmed": bool(payload.get("confirmed", False)),
        "score": float(payload.get("score", 0.0)),
        "reason": str(payload.get("reason", "")),
        "evidence": dict(payload.get("evidence", {})),
    }
