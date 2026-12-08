"""Role charters, and one synthetic lead per role that MUST be rejected.

If the fixtures only cover the happy path, nothing has been tested.
"""

from __future__ import annotations

import pytest

from grok_agents.models import Stage, Verdict
from grok_agents.roles.auditor import Auditor
from grok_agents.roles.base import BaseRole, Context, MissingBoundary, Role
from grok_agents.roles.scout import Scout
from tests.conftest import GOOD_ADDR

CLEAN_CHECKS = {
    "mint_authority": "revoked",
    "freeze_authority": "revoked",
    "lp_locked": True,
    "creator_share": 0.04,
    "liquidity_usd": 40_000,
    "transfer_tax": 0.0,
}


class StubMarket:
    def __init__(self, pairs: list[dict]) -> None:
        self.pairs = pairs

    def recent_pairs(self, limit: int = 50) -> list[dict]:
        return self.pairs[:limit]


class StubChain:
    def __init__(self, checks: dict) -> None:
        self.checks = checks

    def token_report(self, address: str) -> dict:
        return self.checks


def test_a_role_without_a_boundary_cannot_be_declared() -> None:
    with pytest.raises(MissingBoundary):

        class Rogue(BaseRole):
            name = "rogue"
            owns = "everything"
            good = "vibes"
            # boundary deliberately absent


def test_a_boundary_without_a_stop_block_is_not_a_boundary() -> None:
    with pytest.raises(MissingBoundary):

        class Vague(BaseRole):
            name = "vague"
            owns = "things"
            good = "good things"
            boundary = "be careful"


def test_roles_satisfy_the_protocol_and_publish_a_charter() -> None:
    for role in (Scout(), Auditor()):
        assert isinstance(role, Role)
        charter = role.charter()
        assert "WHERE YOU STOP" in charter
        assert "OWNS:" in charter and "GOOD:" in charter


def test_no_role_charter_mentions_execution() -> None:
    """The boundary text is the artifact readers copy. Keep it unambiguous."""
    for role in (Scout(), Auditor()):
        assert "never sign" in role.boundary.lower() or "do not place" in role.boundary.lower()


# -- scout ---------------------------------------------------------------


def test_scout_emits_leads_for_plausible_candidates() -> None:
    market = StubMarket(
        [
            {
                "address": GOOD_ADDR,
                "symbol": "TEST",
                "liquidity_usd": 40_000,
                "age_minutes": 30,
                "holders": 400,
            }
        ]
    )
    messages = Scout().run(Context(sources={"market": market}, params={"limit": 10}, now=1.0))
    assert len(messages) == 1
    assert messages[0].stage is Stage.SCAN
    assert messages[0].address == GOOD_ADDR
    assert messages[0].lead_id == "001"


def test_scout_rejects_the_synthetic_dud() -> None:
    """Thin liquidity, three holders, a day and a half old. Must never become a lead."""
    market = StubMarket(
        [
            {
                "address": GOOD_ADDR,
                "symbol": "DUD",
                "liquidity_usd": 120,
                "age_minutes": 2_200,
                "holders": 3,
            },
            {"address": "", "symbol": "NOADDR", "liquidity_usd": 90_000, "holders": 900},
        ]
    )
    assert Scout().run(Context(sources={"market": market}, params={"limit": 10})) == []


# -- auditor -------------------------------------------------------------


def test_auditor_clears_a_clean_token(lead) -> None:
    ctx = Context(lead=lead, sources={"chain": StubChain(CLEAN_CHECKS)}, now=2.0)
    (message,) = Auditor().run(ctx)
    assert message.stage is Stage.AUDIT
    assert message.payload["verdict"] == Verdict.CLEAR.value


@pytest.mark.parametrize(
    ("override", "expected_reason"),
    [
        ({"mint_authority": "9xQe...creator"}, "mint_authority_active"),
        ({"freeze_authority": "9xQe...creator"}, "freeze_authority_active"),
        ({"lp_locked": False}, "lp_unlocked"),
        ({"creator_share": 0.61}, "creator_share_high"),
        ({"liquidity_usd": 800}, "liquidity_below_floor"),
        ({"transfer_tax": 0.05}, "transfer_tax"),
    ],
)
def test_auditor_rejects_the_synthetic_rug(lead, override: dict, expected_reason: str) -> None:
    """One synthetic lead per structural defect. Each MUST come back REJECT."""
    checks = {**CLEAN_CHECKS, **override}
    ctx = Context(lead=lead, sources={"chain": StubChain(checks)}, now=2.0)
    (message,) = Auditor().run(ctx)
    assert message.payload["verdict"] == Verdict.REJECT.value
    assert message.payload["reason"] == expected_reason
    assert expected_reason in message.payload["checks"]["reject_reasons"]


def test_auditor_needs_a_lead() -> None:
    with pytest.raises(ValueError):
        Auditor().run(Context(sources={"chain": StubChain(CLEAN_CHECKS)}))


# -- flow ----------------------------------------------------------------

CLEAN_DISTRIBUTION = {
    "holders": 1180,
    "top10_share": 0.21,
    "creator_share": 0.03,
    "sniper_share": 0.09,
    "bundled_wallets": 0,
}


class StubDistribution:
    def __init__(self, distribution: dict) -> None:
        self.distribution = distribution

    def holder_distribution(self, address: str) -> dict:
        return self.distribution


def test_flow_confirms_a_wide_holder_base(lead) -> None:
    from grok_agents.roles.flow import FlowAnalyst

    ctx = Context(lead=lead, sources={"chain": StubDistribution(CLEAN_DISTRIBUTION)}, now=3.0)
    (message,) = FlowAnalyst().run(ctx)
    assert message.stage is Stage.FLOW
    assert message.payload["confirmed"] is True
    assert message.payload["score"] > 0.6


@pytest.mark.parametrize(
    ("override", "expected_reason"),
    [
        ({"top10_share": 0.72}, "top10_concentration"),
        ({"sniper_share": 0.55}, "sniper_share_high"),
        ({"bundled_wallets": 6}, "bundled_wallets"),
        ({"holders": 40}, "holder_count_low"),
    ],
)
def test_flow_declines_the_synthetic_bundle(lead, override: dict, expected_reason: str) -> None:
    """Ten wallets funded from one. Must never come back confirmed."""
    from grok_agents.roles.flow import FlowAnalyst

    distribution = {**CLEAN_DISTRIBUTION, **override}
    ctx = Context(lead=lead, sources={"chain": StubDistribution(distribution)}, now=3.0)
    (message,) = FlowAnalyst().run(ctx)
    assert message.payload["confirmed"] is False
    assert message.payload["reason"] == expected_reason


# -- social --------------------------------------------------------------

CLEAN_ACTIVITY = {
    "mentions_1h": 240,
    "unique_authors": 155,
    "bot_ratio": 0.18,
    "median_account_age_days": 410,
    "prior_mentions_1h": 60,
}


class StubSocial:
    def __init__(self, activity: dict) -> None:
        self.activity = activity

    def social_activity(self, address: str) -> dict:
        return self.activity


def test_social_confirms_real_attention(lead) -> None:
    from grok_agents.roles.social import SocialAnalyst

    ctx = Context(lead=lead, sources={"market": StubSocial(CLEAN_ACTIVITY)}, now=4.0)
    (message,) = SocialAnalyst().run(ctx)
    assert message.payload["confirmed"] is True
    assert message.payload["evidence"]["velocity"] == 4.0


@pytest.mark.parametrize(
    ("override", "expected_reason"),
    [
        ({"unique_authors": 9}, "author_count_low"),
        ({"bot_ratio": 0.86}, "bot_ratio_high"),
        ({"median_account_age_days": 3}, "accounts_too_new"),
        ({"mentions_1h": 61}, "velocity_flat"),
    ],
)
def test_social_declines_the_synthetic_botnet(lead, override: dict, expected_reason: str) -> None:
    """900 mentions from 21 four-day-old accounts. Must never come back confirmed."""
    from grok_agents.roles.social import SocialAnalyst

    activity = {**CLEAN_ACTIVITY, **override}
    ctx = Context(lead=lead, sources={"market": StubSocial(activity)}, now=4.0)
    (message,) = SocialAnalyst().run(ctx)
    assert message.payload["confirmed"] is False
    assert message.payload["reason"] == expected_reason


def test_social_handles_a_cold_start_without_dividing_by_zero(lead) -> None:
    activity = {**CLEAN_ACTIVITY, "prior_mentions_1h": 0}
    from grok_agents.roles.social import SocialAnalyst

    (message,) = SocialAnalyst().run(
        Context(lead=lead, sources={"market": StubSocial(activity)}, now=4.0)
    )
    assert message.payload["evidence"]["velocity"] is None
    assert message.payload["confirmed"] is True


# -- reporter ------------------------------------------------------------


def _full_messages(**kwargs):
    from tests.conftest import audit_msg, confirm_msg, scan_msg

    return [
        scan_msg(),
        audit_msg(),
        confirm_msg(Stage.FLOW, ts=3.0),
        confirm_msg(Stage.SOCIAL, ts=4.0, **kwargs),
    ]


def test_reporter_assembles_a_brief(lead) -> None:
    from grok_agents.roles.reporter import Reporter, render

    ctx = Context(lead=lead, messages=tuple(_full_messages()), now=5.0)
    (message,) = Reporter().run(ctx)
    assert message.stage is Stage.REPORT
    text = render(Reporter().build(ctx))
    assert lead.address in text
    assert "base rate" in text
    assert "10.2%" in text or "10.2" in text


def test_a_brief_never_recommends(lead) -> None:
    """The artifact a human reads must not contain a call to action."""
    from grok_agents.roles.reporter import Reporter, render

    text = render(Reporter().build(Context(lead=lead, messages=tuple(_full_messages()), now=5.0)))
    lowered = text.lower()
    for forbidden in ("buy ", "sell ", "position size", "entry price", "take profit", "ape"):
        assert forbidden not in lowered
    assert "not a recommendation" in lowered


def test_reporter_refuses_an_incomplete_thread(lead) -> None:
    from grok_agents.funnel import StageSkipped
    from grok_agents.roles.reporter import Reporter
    from tests.conftest import audit_msg, scan_msg

    ctx = Context(lead=lead, messages=(scan_msg(), audit_msg()), now=5.0)
    with pytest.raises(StageSkipped):
        Reporter().run(ctx)


def test_reporter_refuses_a_rejected_thread(lead) -> None:
    from grok_agents.funnel import ThreadTerminated
    from grok_agents.models import Verdict as V
    from grok_agents.roles.reporter import Reporter
    from tests.conftest import audit_msg, confirm_msg, scan_msg

    messages = (
        scan_msg(),
        audit_msg(verdict=V.REJECT, reason="lp_unlocked"),
        confirm_msg(Stage.FLOW, ts=3.0),
        confirm_msg(Stage.SOCIAL, ts=4.0),
    )
    with pytest.raises(ThreadTerminated):
        Reporter().run(Context(lead=lead, messages=messages, now=5.0))


def test_reporter_refuses_a_drifted_address(lead) -> None:
    from grok_agents.roles.reporter import Reporter
    from grok_agents.thread import AddressMismatch
    from tests.conftest import TYPO_ADDR, audit_msg, confirm_msg, scan_msg

    messages = (
        scan_msg(),
        audit_msg(),
        confirm_msg(Stage.FLOW, ts=3.0),
        confirm_msg(Stage.SOCIAL, address=TYPO_ADDR, ts=4.0),
    )
    with pytest.raises(AddressMismatch):
        Reporter().run(Context(lead=lead, messages=messages, now=5.0))
