# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Funnel counters and the handoff order."""

from __future__ import annotations

import pytest

from grok_agents.funnel import StageSkipped, ThreadTerminated, assert_can_run, funnel, route
from grok_agents.models import Stage, Verdict
from tests.conftest import audit_msg, confirm_msg, report_msg, scan_msg


def test_route_is_scout_auditor_confirmers_reporter() -> None:
    assert route(Stage.SCAN) == (Stage.AUDIT,)
    assert route(Stage.AUDIT) == (Stage.FLOW, Stage.SOCIAL)
    assert route(Stage.FLOW) == (Stage.REPORT,)
    assert route(Stage.REPORT) == ()


def test_a_stage_cannot_be_skipped() -> None:
    with pytest.raises(StageSkipped) as excinfo:
        assert_can_run(Stage.FLOW, [Stage.SCAN])
    assert "audit" in str(excinfo.value)
    with pytest.raises(StageSkipped):
        assert_can_run(Stage.REPORT, [Stage.SCAN, Stage.AUDIT, Stage.FLOW])
    assert_can_run(Stage.REPORT, [Stage.SCAN, Stage.AUDIT, Stage.FLOW, Stage.SOCIAL])


def test_reject_is_terminal() -> None:
    with pytest.raises(ThreadTerminated):
        assert_can_run(Stage.FLOW, [Stage.SCAN, Stage.AUDIT], verdict=Verdict.REJECT)


def test_funnel_counts_a_mixed_window() -> None:
    messages = [
        # 047: full pass
        scan_msg("047"),
        audit_msg("047"),
        confirm_msg(Stage.FLOW, "047"),
        confirm_msg(Stage.SOCIAL, "047"),
        report_msg("047"),
        # 048: cleared, then one confirmer says no
        scan_msg("048"),
        audit_msg("048"),
        confirm_msg(Stage.FLOW, "048", confirmed=True),
        confirm_msg(Stage.SOCIAL, "048", confirmed=False, score=0.1, reason="bot_ratio_high"),
        # 049, 050: rejected on chain
        scan_msg("049"),
        audit_msg("049", verdict=Verdict.REJECT, reason="mint_authority_active"),
        scan_msg("050"),
        audit_msg("050", verdict=Verdict.REJECT, reason="mint_authority_active"),
    ]
    report = funnel(messages)
    assert (report.scanned, report.cleared, report.confirmed, report.reported) == (4, 2, 1, 1)
    assert report.clear_rate == 0.5
    assert report.confirm_rate == 0.5
    assert report.top_reject_reasons[0] == ("mint_authority_active", 2)
    assert ("social:bot_ratio_high", 1) in report.top_reject_reasons
    assert "clear_rate" in report.render()


def test_empty_window_has_no_division_by_zero() -> None:
    report = funnel([])
    assert report.scanned == 0
    assert report.clear_rate == 0.0
    assert report.confirm_rate == 0.0


def test_confirmation_without_clearance_does_not_count() -> None:
    """A confirmer cannot rescue a rejected lead, even if a message leaks in."""
    messages = [
        scan_msg("051"),
        audit_msg("051", verdict=Verdict.REJECT, reason="lp_unlocked"),
        confirm_msg(Stage.FLOW, "051"),
        confirm_msg(Stage.SOCIAL, "051"),
    ]
    assert funnel(messages).confirmed == 0
