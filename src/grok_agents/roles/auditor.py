# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""On-chain clearance. The only stage that can kill a thread outright.

The auditor answers one question: is there a structural reason this lead cannot
be researched honestly? Live mint authority, live freeze authority, unlocked
liquidity, a creator holding half the supply. It does not answer whether the
thing will go up. Nothing in this desk answers that.
"""

from __future__ import annotations

from typing import Any

from ..models import Clearance, Message, Stage, Verdict
from .base import BaseRole, Context

AUDITOR_OWNS = "Structural on-chain clearance: the reasons to stop looking at a lead."
AUDITOR_GOOD = (
    "A CLEAR or a REJECT with a named reason and the raw checks attached, so the "
    "funnel can count reject reasons and a human can re-run the same read."
)
AUDITOR_BOUNDARY = """WHERE YOU STOP
CLEAR means "nothing structural disqualifies this". It never means "good".
You do not score upside, forecast price, or imply a size.
You read public chain state. You never sign, submit, or simulate a transaction.
You never call another role; a REJECT ends the thread by routing, not by you.
"""

#: A creator sitting on more than this share of supply is a structural reject.
CREATOR_SHARE_LIMIT = 0.20


class Auditor(BaseRole):
    name = "auditor"
    owns = AUDITOR_OWNS
    good = AUDITOR_GOOD
    boundary = AUDITOR_BOUNDARY

    def __init__(
        self,
        creator_share_limit: float = CREATOR_SHARE_LIMIT,
        min_liquidity_usd: float = 5_000.0,
    ) -> None:
        self.creator_share_limit = creator_share_limit
        self.min_liquidity_usd = min_liquidity_usd

    def run(self, ctx: Context) -> list[Message]:
        lead = ctx.require_lead()
        checks: dict[str, Any] = dict(ctx.source("chain").token_report(lead.address))
        clearance = self.clear(checks)
        return [
            Message(
                lead_id=lead.lead_id,
                stage=Stage.AUDIT,
                address=lead.address,
                role=self.name,
                payload=clearance.model_dump(mode="json"),
                ts=ctx.now,
            )
        ]

    def clear(self, checks: dict[str, Any]) -> Clearance:
        """Pure decision function, so the reject cases are trivially testable."""
        reasons: list[str] = []
        if checks.get("mint_authority") not in (None, "", "revoked"):
            reasons.append("mint_authority_active")
        if checks.get("freeze_authority") not in (None, "", "revoked"):
            reasons.append("freeze_authority_active")
        if not checks.get("lp_locked", False) and not checks.get("lp_burned", False):
            reasons.append("lp_unlocked")
        creator_share = float(checks.get("creator_share", 0.0))
        if creator_share > self.creator_share_limit:
            reasons.append("creator_share_high")
        liquidity = float(checks.get("liquidity_usd", 0.0))
        if liquidity < self.min_liquidity_usd:
            reasons.append("liquidity_below_floor")
        if checks.get("transfer_tax", 0.0):
            reasons.append("transfer_tax")

        if reasons:
            return Clearance(
                verdict=Verdict.REJECT,
                reason=reasons[0],
                checks={**checks, "reject_reasons": reasons},
            )
        return Clearance(verdict=Verdict.CLEAR, reason="", checks=checks)
