# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Schemas for everything that crosses a module boundary.

Nothing in here describes an order, a position or a size. That is deliberate:
the type system is the first place the boundary in CLAUDE.md is enforced.
"""

from __future__ import annotations

import time
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Stage(StrEnum):
    """Pipeline stages, in handoff order. See funnel.route()."""

    SCAN = "scan"
    AUDIT = "audit"
    FLOW = "flow"
    SOCIAL = "social"
    REPORT = "report"


class Verdict(StrEnum):
    CLEAR = "CLEAR"
    REJECT = "REJECT"


def _now() -> float:
    return time.time()


class Lead(BaseModel):
    """A candidate emitted by the scout. Not a recommendation, a thing to look at."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    lead_id: str = Field(min_length=1)
    address: str = Field(min_length=1)
    symbol: str = ""
    source: str = Field(min_length=1)
    team: str = ""  # "" is the solo desk; a league run stamps every lead
    discovered_at: float = Field(default_factory=_now)
    metrics: dict[str, Any] = Field(default_factory=dict)

    @field_validator("address")
    @classmethod
    def _no_whitespace(cls, v: str) -> str:
        if v.strip() != v or not v.strip():
            raise ValueError("address must be a bare, stripped string")
        return v


class Clearance(BaseModel):
    """The auditor's output. REJECT is terminal for the whole thread."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    verdict: Verdict
    reason: str = ""
    checks: dict[str, Any] = Field(default_factory=dict)

    @field_validator("reason")
    @classmethod
    def _reject_needs_reason(cls, v: str, info: Any) -> str:
        if info.data.get("verdict") == Verdict.REJECT and not v:
            raise ValueError("a REJECT must carry a reason; the funnel counts them")
        return v


class Confirmation(BaseModel):
    """A confirmer's output. `confirmed=False` is a soft no, not a thread killer."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    confirmed: bool
    score: float = Field(ge=0.0, le=1.0)
    reason: str = ""
    evidence: dict[str, Any] = Field(default_factory=dict)


class Message(BaseModel):
    """The unit of the ledger. Every message repeats lead_id and address."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    lead_id: str = Field(min_length=1)
    stage: Stage
    address: str = Field(min_length=1)
    role: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)
    ts: float = Field(default_factory=_now)
    team: str = ""  # teams never read each other's messages; see teams.py


class Brief(BaseModel):
    """The human-facing artifact. The last field is not decoration."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    lead_id: str
    address: str
    symbol: str = ""
    team: str = ""
    verdict: Verdict
    sections: list[tuple[str, str]] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    scores: dict[str, float] = Field(default_factory=dict)
    caveat: str = (
        "Research only. No order was placed, none is suggested, no size is implied. "
        "At the measured base rate a confirmed lead is still most likely to fail."
    )
