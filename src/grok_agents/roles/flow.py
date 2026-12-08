"""Holder and wallet distribution. One of two confirmers.

Distribution is the cheapest lie to catch: a chart can be drawn by ten wallets
funded from one, and the holder table says so plainly. This role confirms or
declines to confirm. It never revives a lead the auditor rejected, and its
`confirmed=True` means "distribution does not contradict the story", not "buy".
"""

from __future__ import annotations

from typing import Any

from ..models import Confirmation, Message, Stage
from .base import BaseRole, Context

FLOW_OWNS = "Holder and wallet distribution: who actually holds this, and how they got in."
FLOW_GOOD = (
    "A confirmation with the distribution numbers attached and a named reason when "
    "it declines, so the funnel can count why confirmers disagree with the scout."
)
FLOW_BOUNDARY = """WHERE YOU STOP
You confirm distribution, nothing else. You do not forecast, price, or size.
You never call another role; you never re-open a lead the auditor rejected.
You read public chain state. You never sign or submit a transaction.
A confirmation is not advice, and three of them are still not advice.
"""

MAX_TOP10_SHARE = 0.40
MAX_SNIPER_SHARE = 0.30
MIN_HOLDERS = 150


class FlowAnalyst(BaseRole):
    name = "flow"
    owns = FLOW_OWNS
    good = FLOW_GOOD
    boundary = FLOW_BOUNDARY

    def __init__(
        self,
        max_top10_share: float = MAX_TOP10_SHARE,
        max_sniper_share: float = MAX_SNIPER_SHARE,
        min_holders: int = MIN_HOLDERS,
    ) -> None:
        self.max_top10_share = max_top10_share
        self.max_sniper_share = max_sniper_share
        self.min_holders = min_holders

    def run(self, ctx: Context) -> list[Message]:
        lead = ctx.require_lead()
        distribution = dict(ctx.source("chain").holder_distribution(lead.address))
        confirmation = self.assess(distribution)
        return [
            Message(
                lead_id=lead.lead_id,
                stage=Stage.FLOW,
                address=lead.address,
                role=self.name,
                payload=confirmation.model_dump(mode="json"),
                ts=ctx.now,
            )
        ]

    def assess(self, distribution: dict[str, Any]) -> Confirmation:
        top10 = float(distribution.get("top10_share", 1.0))
        snipers = float(distribution.get("sniper_share", 1.0))
        bundled = int(distribution.get("bundled_wallets", 0))
        holders = int(distribution.get("holders", 0))

        reasons: list[str] = []
        if top10 > self.max_top10_share:
            reasons.append("top10_concentration")
        if snipers > self.max_sniper_share:
            reasons.append("sniper_share_high")
        if bundled:
            reasons.append("bundled_wallets")
        if holders < self.min_holders:
            reasons.append("holder_count_low")

        score = _score(
            [
                1.0 - min(top10 / self.max_top10_share, 1.0) if self.max_top10_share else 0.0,
                1.0 - min(snipers / self.max_sniper_share, 1.0) if self.max_sniper_share else 0.0,
                0.0 if bundled else 1.0,
                min(holders / (self.min_holders * 4), 1.0),
            ]
        )
        return Confirmation(
            confirmed=not reasons,
            score=score,
            reason=reasons[0] if reasons else "",
            evidence={**distribution, "failed_checks": reasons},
        )


def _score(components: list[float]) -> float:
    clamped = [min(max(value, 0.0), 1.0) for value in components]
    return round(sum(clamped) / len(clamped), 3)
