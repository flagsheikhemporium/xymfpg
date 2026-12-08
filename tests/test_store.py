# free signals: https://194-242-56-10.sslip.io/m/gh
"""Storage round-trips, and the check that survives a restart."""

from __future__ import annotations

import pytest

from grok_agents.models import Stage
from grok_agents.store import Store
from grok_agents.thread import AddressMismatch
from tests.conftest import GOOD_ADDR, TYPO_ADDR, audit_msg, confirm_msg, scan_msg


@pytest.fixture
def store(tmp_path) -> Store:
    with Store(tmp_path / "desk.db") as s:
        yield s


def test_lead_round_trip(store: Store, lead) -> None:
    store.save_lead(lead)
    loaded = store.load_lead("047")
    assert loaded == lead
    assert [x.lead_id for x in store.iter_leads()] == ["047"]


def test_thread_round_trip(store: Store, lead) -> None:
    store.save_lead(lead)
    for message in (scan_msg(), audit_msg(), confirm_msg(Stage.FLOW)):
        store.append_message(message)
    thread = store.load_thread("047")
    assert thread.stages == (Stage.SCAN, Stage.AUDIT, Stage.FLOW)


def test_store_refuses_to_persist_address_drift(store: Store, lead) -> None:
    store.save_lead(lead)
    store.append_message(scan_msg())
    with pytest.raises(AddressMismatch):
        store.append_message(audit_msg(address=TYPO_ADDR))
    assert len(store.load_messages("047")) == 1


def test_missing_thread_raises(store: Store) -> None:
    with pytest.raises(KeyError):
        store.load_thread("nope")


def test_since_filter(store: Store, lead) -> None:
    store.save_lead(lead)
    store.append_message(scan_msg(ts=10.0))
    store.append_message(audit_msg(ts=20.0))
    assert len(store.load_messages(since=15.0)) == 1
    assert store.load_messages()[0].address == GOOD_ADDR
