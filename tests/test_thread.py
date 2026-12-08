"""The thread tests. The one-character test is the reason this module exists."""

from __future__ import annotations

import pytest

from grok_agents.models import Stage, Verdict
from grok_agents.thread import (
    AddressMismatch,
    IncompleteThread,
    LeadMismatch,
    Thread,
    assert_address_consistent,
)
from tests.conftest import (
    GOOD_ADDR,
    TYPO_ADDR,
    audit_msg,
    confirm_msg,
    report_msg,
    scan_msg,
)


def test_one_character_address_drift_is_caught_on_append() -> None:
    thread = Thread("047", GOOD_ADDR)
    thread.append(scan_msg())
    with pytest.raises(AddressMismatch) as excinfo:
        thread.append(audit_msg(address=TYPO_ADDR))
    text = str(excinfo.value)
    assert GOOD_ADDR in text and TYPO_ADDR in text, "the error must print both addresses"
    assert "first difference at index 41" in text


def test_one_character_address_drift_is_caught_across_the_ledger() -> None:
    messages = [scan_msg(), audit_msg(), confirm_msg(Stage.FLOW, address=TYPO_ADDR)]
    with pytest.raises(AddressMismatch):
        assert_address_consistent("047", messages)


def test_address_consistency_ignores_other_leads() -> None:
    messages = [scan_msg(), scan_msg(lead_id="048", address=TYPO_ADDR)]
    assert_address_consistent("047", messages)


def test_unknown_lead_raises() -> None:
    with pytest.raises(LeadMismatch):
        assert_address_consistent("999", [scan_msg()])


def test_foreign_message_rejected() -> None:
    thread = Thread("047", GOOD_ADDR)
    with pytest.raises(LeadMismatch):
        thread.append(scan_msg(lead_id="048"))


def test_missing_stage_blocks_the_report() -> None:
    thread = Thread("047", GOOD_ADDR)
    thread.extend([scan_msg(), audit_msg(), confirm_msg(Stage.FLOW)])
    assert thread.missing_stages() == (Stage.SOCIAL, Stage.REPORT)
    with pytest.raises(IncompleteThread) as excinfo:
        thread.assert_complete()
    assert "social" in str(excinfo.value)


def test_reject_is_terminal_and_therefore_complete() -> None:
    thread = Thread("047", GOOD_ADDR)
    thread.extend([scan_msg(), audit_msg(verdict=Verdict.REJECT, reason="mint_authority_active")])
    assert thread.is_terminal()
    assert thread.missing_stages() == ()
    thread.assert_complete()


def test_full_thread_passes() -> None:
    thread = Thread("047", GOOD_ADDR)
    thread.extend(
        [
            scan_msg(),
            audit_msg(),
            confirm_msg(Stage.FLOW, ts=3.0),
            confirm_msg(Stage.SOCIAL, ts=4.0),
            report_msg(),
        ]
    )
    thread.assert_complete()
    assert thread.clearance_verdict() is Verdict.CLEAR
    assert_address_consistent("047", list(thread.messages))
