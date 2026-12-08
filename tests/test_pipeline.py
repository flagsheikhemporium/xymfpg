# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""The route, end to end, on the bundled fixtures."""

from __future__ import annotations

import pytest

from grok_agents.funnel import StageSkipped, ThreadTerminated, assert_can_run
from grok_agents.models import Stage, Verdict
from grok_agents.pipeline import run_cycle
from grok_agents.sources.chain import StubChainSource
from grok_agents.sources.market import StubMarketSource
from grok_agents.store import Store
from grok_agents.thread import assert_address_consistent


@pytest.fixture
def desk_run(tmp_path):
    sources = {"market": StubMarketSource(), "chain": StubChainSource()}
    with Store(tmp_path / "desk.db") as store:
        report = run_cycle(store, sources, limit=50, clock=lambda: 1_000.0, verbose=False)
        yield report, store


def test_one_cycle_over_the_fixture_universe(desk_run) -> None:
    report, _ = desk_run
    # 10 pairs in, 3 dropped by the scout (thin, stale, 11 holders)
    assert report.scanned == 7
    # 4 rejected on chain: live mint, unlocked lp, creator at 61%, transfer tax
    assert report.cleared == 3
    # of the 3 cleared: one bundled holder table, one botnet, one clean
    assert report.confirmed == 1
    assert report.reported == 1
    assert report.clear_rate == pytest.approx(3 / 7)
    assert report.confirm_rate == pytest.approx(1 / 3)


def test_the_funnel_names_why_leads_died(desk_run) -> None:
    report, _ = desk_run
    reasons = dict(report.top_reject_reasons)
    assert "mint_authority_active" in reasons
    assert "lp_unlocked" in reasons
    assert any(key.startswith("flow:") for key in reasons)


def test_a_rejected_lead_never_reaches_a_confirmer(desk_run) -> None:
    _, store = desk_run
    for lead in store.iter_leads():
        thread = store.load_thread(lead.lead_id)
        if thread.clearance_verdict() is not Verdict.REJECT:
            continue
        assert thread.stages == (Stage.SCAN, Stage.AUDIT)
        with pytest.raises(ThreadTerminated):
            assert_can_run(Stage.FLOW, thread.stages, thread.clearance_verdict())


def test_an_unconfirmed_lead_gets_no_brief(desk_run) -> None:
    _, store = desk_run
    briefed = [
        lead.lead_id
        for lead in store.iter_leads()
        if Stage.REPORT in store.load_thread(lead.lead_id).stages
    ]
    assert len(briefed) == 1
    thread = store.load_thread(briefed[0])
    for stage in (Stage.FLOW, Stage.SOCIAL):
        payload = next(m.payload for m in thread.messages if m.stage is stage)
        assert payload["confirmed"] is True


def test_every_stored_thread_is_address_consistent(desk_run) -> None:
    _, store = desk_run
    messages = store.load_messages()
    for lead in store.iter_leads():
        assert_address_consistent(lead.lead_id, messages)


def test_a_second_cycle_keeps_numbering_going(tmp_path) -> None:
    sources = {"market": StubMarketSource(), "chain": StubChainSource()}
    with Store(tmp_path / "desk.db") as store:
        run_cycle(store, sources, limit=50, clock=lambda: 1_000.0, verbose=False)
        run_cycle(store, sources, limit=50, clock=lambda: 2_000.0, verbose=False)
        ids = [lead.lead_id for lead in store.iter_leads()]
    assert ids[:2] == ["001", "002"]
    assert "008" in ids, "the second cycle must not reuse lead ids"
    assert len(ids) == len(set(ids))


def test_the_scout_limit_is_honoured(tmp_path) -> None:
    sources = {"market": StubMarketSource(), "chain": StubChainSource()}
    with Store(tmp_path / "desk.db") as store:
        report = run_cycle(store, sources, limit=3, clock=lambda: 1.0, verbose=False)
    assert report.scanned <= 3


def test_route_cannot_be_short_circuited() -> None:
    """Even by hand: the reporter refuses a thread that skipped a confirmer."""
    with pytest.raises(StageSkipped):
        assert_can_run(Stage.REPORT, [Stage.SCAN, Stage.AUDIT, Stage.FLOW])
