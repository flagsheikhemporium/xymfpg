"""Discovery. The widest, cheapest, dumbest stage in the desk.

The scout's job is recall, not precision. It is measured by what the auditor
does with its output: 300 scans producing 2 clears is a scout shovelling noise,
and that shows up in the funnel, not in the scout's own opinion of itself.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from ..models import Lead, Message, Stage
from .base import BaseRole, Context

SCOUT_OWNS = "The top of the funnel: finding candidates worth an auditor's time."
SCOUT_GOOD = (
    "A lead with a bare contract address, the source it came from, and the few "
    "numbers that made it interesting. Wide recall, no opinion attached."
)
SCOUT_BOUNDARY = """WHERE YOU STOP
You emit leads. You do not clear them, score them, or rank them.
You never call another role; the pipeline routes your messages.
You do not say whether a lead is good, tradable, or worth money.
You do not place, size, or suggest a position. This desk has no such verb.
"""


def _sequential_ids(start: int = 1) -> Callable[[], str]:
    counter = {"n": start}

    def next_id() -> str:
        value = counter["n"]
        counter["n"] += 1
        return f"{value:03d}"

    return next_id


class Scout(BaseRole):
    name = "scout"
    owns = SCOUT_OWNS
    good = SCOUT_GOOD
    boundary = SCOUT_BOUNDARY

    def __init__(
        self,
        next_id: Callable[[], str] | None = None,
        min_liquidity_usd: float = 5_000.0,
        max_age_minutes: float = 24 * 60,
        min_holders: int = 50,
    ) -> None:
        self.next_id = next_id or _sequential_ids()
        self.min_liquidity_usd = min_liquidity_usd
        self.max_age_minutes = max_age_minutes
        self.min_holders = min_holders

    def run(self, ctx: Context) -> list[Message]:
        limit = int(ctx.params.get("limit", 50))
        candidates: Iterable[dict[str, Any]] = ctx.source("market").recent_pairs(limit=limit)
        messages: list[Message] = []
        for candidate in candidates:
            lead = self._to_lead(candidate)
            if lead is None:
                continue
            messages.append(
                Message(
                    lead_id=lead.lead_id,
                    stage=Stage.SCAN,
                    address=lead.address,
                    role=self.name,
                    payload=lead.model_dump(mode="json"),
                    ts=ctx.now or lead.discovered_at,
                )
            )
        return messages

    def _to_lead(self, candidate: dict[str, Any]) -> Lead | None:
        address = str(candidate.get("address", "")).strip()
        if not address:
            return None
        liquidity = float(candidate.get("liquidity_usd", 0.0))
        age = float(candidate.get("age_minutes", 0.0))
        holders = int(candidate.get("holders", 0))
        if liquidity < self.min_liquidity_usd:
            return None
        if age > self.max_age_minutes:
            return None
        if holders < self.min_holders:
            return None
        return Lead(
            lead_id=self.next_id(),
            address=address,
            symbol=str(candidate.get("symbol", "")),
            source=str(candidate.get("source", "market")),
            discovered_at=float(candidate.get("ts", 0.0)) or 0.0,
            metrics={
                "liquidity_usd": liquidity,
                "age_minutes": age,
                "holders": holders,
                "volume_24h_usd": float(candidate.get("volume_24h_usd", 0.0)),
            },
        )
