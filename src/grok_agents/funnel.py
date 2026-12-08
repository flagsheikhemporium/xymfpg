# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""The funnel: routing, and the health metric you read before anything else.

Two things live here. `route` enforces the handoff order, so a stage cannot be
skipped and a REJECT is terminal. `funnel` counts what actually happened, per
window, which is the only honest way to tell whether the desk is working.

Read the funnel first. 300 scans producing 2 clears means the scout is
shovelling noise. 40 clears producing 1 confirm means the scout and the
confirmers disagree about what a good setup is.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from .models import Message, Stage, Verdict

#: scout -> auditor -> (flow, social) -> reporter
ROUTE: dict[Stage, tuple[Stage, ...]] = {
    Stage.SCAN: (Stage.AUDIT,),
    Stage.AUDIT: (Stage.FLOW, Stage.SOCIAL),
    Stage.FLOW: (Stage.REPORT,),
    Stage.SOCIAL: (Stage.REPORT,),
    Stage.REPORT: (),
}

#: What must already be in the ledger before a stage may run.
REQUIRES: dict[Stage, tuple[Stage, ...]] = {
    Stage.SCAN: (),
    Stage.AUDIT: (Stage.SCAN,),
    Stage.FLOW: (Stage.SCAN, Stage.AUDIT),
    Stage.SOCIAL: (Stage.SCAN, Stage.AUDIT),
    Stage.REPORT: (Stage.SCAN, Stage.AUDIT, Stage.FLOW, Stage.SOCIAL),
}


def stage_confirmed(votes: Sequence[bool]) -> bool:
    """A confirmer stage passes on a strict majority. One seat is the usual case.

    Defined here, once, so the router and the counters can never disagree about
    what "confirmed" meant -- a desk whose funnel says something different from
    its ledger is worse than no funnel at all.
    """
    votes = list(votes)
    return bool(votes) and sum(votes) * 2 > len(votes)


class StageSkipped(Exception):
    """A stage was asked to run before the stage it depends on."""


class ThreadTerminated(Exception):
    """Something tried to run after a REJECT. A REJECT is terminal."""


def route(stage: Stage) -> tuple[Stage, ...]:
    """The stages that may run after `stage`."""
    return ROUTE[stage]


def assert_can_run(stage: Stage, done: Sequence[Stage], verdict: Verdict | None = None) -> None:
    """Raise unless `stage` is legal given what the thread already contains."""
    if verdict is Verdict.REJECT and stage is not Stage.AUDIT:
        raise ThreadTerminated(
            f"cannot run {stage.value}: the auditor rejected this lead, and a REJECT is terminal"
        )
    missing = [required for required in REQUIRES[stage] if required not in set(done)]
    if missing:
        raise StageSkipped(
            f"cannot run {stage.value} before {', '.join(m.value for m in missing)}; "
            f"done: {', '.join(d.value for d in done) or '(none)'}"
        )


class FunnelReport(BaseModel):
    """Counters for one window. Rates are 0.0 when the denominator is 0."""

    model_config = ConfigDict(frozen=True)

    scanned: int = 0
    cleared: int = 0
    confirmed: int = 0
    reported: int = 0
    clear_rate: float = 0.0
    confirm_rate: float = 0.0
    top_reject_reasons: list[tuple[str, int]] = []

    def render(self) -> str:
        lines = [
            f"scanned      {self.scanned}",
            f"cleared      {self.cleared}   clear_rate    {self.clear_rate:.3f}",
            f"confirmed    {self.confirmed}   confirm_rate  {self.confirm_rate:.3f}",
            f"reported     {self.reported}",
        ]
        if self.top_reject_reasons:
            lines.append("top reject reasons")
            lines += [f"  {count:>4}  {reason}" for reason, count in self.top_reject_reasons]
        return "\n".join(lines)


def _rate(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def funnel(messages: Sequence[Message], top_n: int = 5) -> FunnelReport:
    """Count the window: scanned -> cleared -> confirmed -> reported."""
    scanned: set[str] = set()
    cleared: set[str] = set()
    confirmations: dict[str, dict[Stage, list[bool]]] = {}
    reported: set[str] = set()
    reasons: Counter[str] = Counter()

    for message in messages:
        lead_id = message.lead_id
        match message.stage:
            case Stage.SCAN:
                scanned.add(lead_id)
            case Stage.AUDIT:
                if message.payload.get("verdict") == Verdict.CLEAR.value:
                    cleared.add(lead_id)
                else:
                    reasons[str(message.payload.get("reason") or "unspecified")] += 1
            case Stage.FLOW | Stage.SOCIAL:
                confirmed = bool(message.payload.get("confirmed"))
                confirmations.setdefault(lead_id, {}).setdefault(message.stage, []).append(
                    confirmed
                )
                if not confirmed:
                    reason = str(message.payload.get("reason") or "unspecified")
                    reasons[f"{message.stage.value}:{reason}"] += 1
            case Stage.REPORT:
                reported.add(lead_id)

    confirmed_leads = {
        lead_id
        for lead_id, votes in confirmations.items()
        if lead_id in cleared
        and stage_confirmed(votes.get(Stage.FLOW, []))
        and stage_confirmed(votes.get(Stage.SOCIAL, []))
    }

    return FunnelReport(
        scanned=len(scanned),
        cleared=len(cleared),
        confirmed=len(confirmed_leads),
        reported=len(reported),
        clear_rate=_rate(len(cleared), len(scanned)),
        confirm_rate=_rate(len(confirmed_leads), len(cleared)),
        top_reject_reasons=[
            (reason, count) for reason, count in reasons.most_common(top_n)
        ],
    )
