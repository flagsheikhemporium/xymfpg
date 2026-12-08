# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Social velocity. The other confirmer, and the more correlated one.

Note the correlation problem before trusting this role: it reads the same public
feeds every other desk reads, at the same minute. Run
`eval.correlation.effective_votes` before treating flow and social as two
independent opinions -- at rho 0.85 the pair is worth about 1.1 votes.
"""

from __future__ import annotations

from typing import Any

from ..models import Confirmation, Message, Stage
from .base import BaseRole, Context

SOCIAL_OWNS = "Attention: how many real accounts are talking, how fast, and since when."
SOCIAL_GOOD = (
    "A confirmation with mention counts, author counts and a bot ratio attached, "
    "and a named reason when it declines."
)
SOCIAL_BOUNDARY = """WHERE YOU STOP
You measure attention. Attention is not value and you never call it that.
You do not forecast price, do not score upside, do not place or size anything.
You never call another role; you never re-open a lead the auditor rejected.
Your vote correlates with every other feed reader on earth; say so, do not hide it.
"""

MIN_UNIQUE_AUTHORS = 40
MAX_BOT_RATIO = 0.40
MIN_MEDIAN_ACCOUNT_AGE_DAYS = 30
MIN_VELOCITY = 1.5


class SocialAnalyst(BaseRole):
    name = "social"
    owns = SOCIAL_OWNS
    good = SOCIAL_GOOD
    boundary = SOCIAL_BOUNDARY

    def __init__(
        self,
        min_unique_authors: int = MIN_UNIQUE_AUTHORS,
        max_bot_ratio: float = MAX_BOT_RATIO,
        min_account_age_days: float = MIN_MEDIAN_ACCOUNT_AGE_DAYS,
        min_velocity: float = MIN_VELOCITY,
    ) -> None:
        self.min_unique_authors = min_unique_authors
        self.max_bot_ratio = max_bot_ratio
        self.min_account_age_days = min_account_age_days
        self.min_velocity = min_velocity

    def run(self, ctx: Context) -> list[Message]:
        lead = ctx.require_lead()
        activity = dict(ctx.source("market").social_activity(lead.address))
        confirmation = self.assess(activity)
        return [
            Message(
                lead_id=lead.lead_id,
                stage=Stage.SOCIAL,
                address=lead.address,
                role=self.name,
                payload=confirmation.model_dump(mode="json"),
                ts=ctx.now,
            )
        ]

    def assess(self, activity: dict[str, Any]) -> Confirmation:
        mentions = float(activity.get("mentions_1h", 0.0))
        prior = float(activity.get("prior_mentions_1h", 0.0))
        authors = int(activity.get("unique_authors", 0))
        bot_ratio = float(activity.get("bot_ratio", 1.0))
        account_age = float(activity.get("median_account_age_days", 0.0))
        velocity = mentions / prior if prior else (mentions and float("inf") or 0.0)

        reasons: list[str] = []
        if authors < self.min_unique_authors:
            reasons.append("author_count_low")
        if bot_ratio > self.max_bot_ratio:
            reasons.append("bot_ratio_high")
        if account_age < self.min_account_age_days:
            reasons.append("accounts_too_new")
        if velocity < self.min_velocity:
            reasons.append("velocity_flat")

        score = _score(
            [
                min(authors / (self.min_unique_authors * 3), 1.0),
                1.0 - min(bot_ratio / self.max_bot_ratio, 1.0) if self.max_bot_ratio else 0.0,
                min(account_age / (self.min_account_age_days * 6), 1.0),
                min(velocity / (self.min_velocity * 3), 1.0) if velocity != float("inf") else 1.0,
            ]
        )
        return Confirmation(
            confirmed=not reasons,
            score=score,
            reason=reasons[0] if reasons else "",
            evidence={
                **activity,
                "velocity": velocity if velocity != float("inf") else None,
                "failed_checks": reasons,
                "note": "correlated with every other feed reader; see eval.correlation",
            },
        )


def _score(components: list[float]) -> float:
    clamped = [min(max(value, 0.0), 1.0) for value in components]
    return round(sum(clamped) / len(clamped), 3)
