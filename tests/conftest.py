# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""Shared fixtures. No secrets here, ever: these files end up in the repo."""

from __future__ import annotations

import pytest

from grok_agents.models import Clearance, Confirmation, Lead, Message, Stage, Verdict

GOOD_ADDR = "So11111111111111111111111111111111111111112"
#: The same address with one character changed. This is the failure mode.
TYPO_ADDR = "So111111111111111111111111111111111111111l2"


@pytest.fixture
def lead() -> Lead:
    return Lead(
        lead_id="047",
        address=GOOD_ADDR,
        symbol="TEST",
        source="fixture",
        discovered_at=1_000.0,
        metrics={"liquidity_usd": 40_000, "age_minutes": 30, "holders": 420},
    )


def scan_msg(lead_id: str = "047", address: str = GOOD_ADDR, ts: float = 1.0) -> Message:
    return Message(
        lead_id=lead_id,
        stage=Stage.SCAN,
        address=address,
        role="scout",
        payload={"symbol": "TEST"},
        ts=ts,
    )


def audit_msg(
    lead_id: str = "047",
    address: str = GOOD_ADDR,
    verdict: Verdict = Verdict.CLEAR,
    reason: str = "",
    ts: float = 2.0,
) -> Message:
    clearance = Clearance(verdict=verdict, reason=reason, checks={})
    return Message(
        lead_id=lead_id,
        stage=Stage.AUDIT,
        address=address,
        role="auditor",
        payload=clearance.model_dump(mode="json"),
        ts=ts,
    )


def confirm_msg(
    stage: Stage,
    lead_id: str = "047",
    address: str = GOOD_ADDR,
    confirmed: bool = True,
    score: float = 0.7,
    reason: str = "",
    ts: float = 3.0,
) -> Message:
    confirmation = Confirmation(confirmed=confirmed, score=score, reason=reason)
    return Message(
        lead_id=lead_id,
        stage=stage,
        address=address,
        role=stage.value,
        payload=confirmation.model_dump(mode="json"),
        ts=ts,
    )


def report_msg(lead_id: str = "047", address: str = GOOD_ADDR, ts: float = 5.0) -> Message:
    return Message(
        lead_id=lead_id,
        stage=Stage.REPORT,
        address=address,
        role="reporter",
        payload={"verdict": Verdict.CLEAR.value},
        ts=ts,
    )
