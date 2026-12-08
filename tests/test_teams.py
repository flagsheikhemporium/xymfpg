# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""Rosters, namespaces, and the isolation that makes a league mean anything."""

from __future__ import annotations

import pytest

from grok_agents.models import Message, Stage
from grok_agents.teams import (
    MIN_TEAM_SIZE,
    RosterError,
    assert_team_isolated,
    build_team_desk,
    compose_teams,
    render_roster,
    team_code,
)
from tests.conftest import GOOD_ADDR


def test_twenty_agents_make_four_desks_of_five() -> None:
    teams = compose_teams(20, 4)
    assert len(teams) == 4
    assert [team.size for team in teams] == [5, 5, 5, 5]
    assert [team.code for team in teams] == ["A", "B", "C", "D"]
    for team in teams:
        roles = sorted(agent.role for agent in team.roster)
        assert roles == ["auditor", "flow", "reporter", "scout", "social"]


def test_the_desks_actually_disagree_with_each_other() -> None:
    """A league of clones learns nothing; the theses have to differ."""
    teams = compose_teams(20, 4)
    theses = {team.thesis for team in teams}
    assert len(theses) == 4
    floors = {team.config["scout"]["min_liquidity_usd"] for team in teams}
    assert len(floors) == 4


def test_spare_seats_become_confirmers() -> None:
    teams = compose_teams(28, 4)
    assert [team.size for team in teams] == [7, 7, 7, 7]
    team = teams[0]
    assert len(team.seats("flow")) == 2
    assert len(team.seats("social")) == 2
    assert len(team.seats("scout")) == 1
    assert [agent.label for agent in team.seats("flow")] == ["A.flow", "A.flow2"]


def test_uneven_splits_are_spread_not_dropped() -> None:
    teams = compose_teams(22, 4)
    assert sum(team.size for team in teams) == 22
    assert [team.size for team in teams] == [6, 6, 5, 5]


def test_a_desk_that_cannot_walk_the_route_is_refused() -> None:
    with pytest.raises(RosterError, match="at least"):
        compose_teams(19, 4)
    with pytest.raises(RosterError, match="at least one team"):
        compose_teams(20, 0)
    assert compose_teams(MIN_TEAM_SIZE, 1)[0].size == MIN_TEAM_SIZE


def test_lead_ids_are_namespaced_per_team() -> None:
    teams = compose_teams(20, 4)
    first = [team.next_id() for team in teams]
    ids = [make() for make in first]
    assert ids == ["A-001", "B-001", "C-001", "D-001"]
    assert len(set(ids)) == 4
    assert teams[0].owns("A-001")
    assert not teams[0].owns("B-001")


def test_extra_seats_are_near_copies_not_exact_ones() -> None:
    """Two seats on one stage must differ, or their agreement is 1.0 by construction."""
    desk = build_team_desk(compose_teams(28, 4)[0])
    flow_seats = desk[Stage.FLOW]
    assert len(flow_seats) == 2
    assert flow_seats[1].max_top10_share < flow_seats[0].max_top10_share
    assert flow_seats[1].min_holders > flow_seats[0].min_holders


def test_isolation_catches_a_message_from_another_team() -> None:
    team = compose_teams(20, 4)[0]
    foreign = Message(
        lead_id="B-001", stage=Stage.SCAN, address=GOOD_ADDR, role="scout", team="B"
    )
    with pytest.raises(RosterError, match="never read each other"):
        assert_team_isolated([foreign], team)


def test_isolation_catches_a_lead_from_another_namespace() -> None:
    team = compose_teams(20, 4)[0]
    mislabelled = Message(
        lead_id="B-001", stage=Stage.SCAN, address=GOOD_ADDR, role="scout", team="A"
    )
    with pytest.raises(RosterError, match="namespace"):
        assert_team_isolated([mislabelled], team)


def test_team_codes_survive_a_big_league() -> None:
    assert team_code(0) == "A"
    assert team_code(25) == "Z"
    assert team_code(26) == "AA"
    teams = compose_teams(30 * MIN_TEAM_SIZE, 30)
    assert len({team.code for team in teams}) == 30
    assert len({team.name for team in teams}) == 30, "recycled styles must stay distinguishable"


def test_roster_renders_for_humans() -> None:
    text = render_roster(compose_teams(20, 4))
    assert "4 teams, 20 agents" in text
    assert "A-001" in text
    assert "wide-net" in text
