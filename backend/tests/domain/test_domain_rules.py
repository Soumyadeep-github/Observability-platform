"""Pure domain rules: no SQLite, FastAPI or HTTP."""
from datetime import datetime, timedelta, timezone

import pytest

from app.domain.errors import Conflict, DomainError, EvidenceRejected, InvalidTransition, NotFound
from app.domain.health import health, parse_time
from app.domain.incidents import apply_transition
from app.domain.lineage import edges_of, neighbourhood
from app.domain.publications import advances_projection, ensure_not_after_clock

NOW = datetime(2026, 11, 1, 12, 0, 0, tzinfo=timezone.utc)


def asset(age, minutes=10, statuses=(), available=True):
    return {"monitorAvailable": available, "freshnessMinutes": minutes,
            "publishedAt": None if age is None else (NOW - timedelta(seconds=age)).isoformat(),
            "checks": [{"status": s} for s in statuses]}


@pytest.mark.parametrize("age,expected", [(480, "healthy"), (481, "warning"), (600, "warning"), (601, "critical"), (-1, "unknown")])
def test_health_thresholds(age, expected):
    assert health(asset(age), NOW) == expected
    assert health(asset(age), NOW.isoformat()) == expected


def test_health_unknown_and_checks():
    assert health(asset(None), NOW) == "unknown"
    assert health(asset(0, available=False), NOW) == "unknown"
    assert health(asset(0, statuses=["ERROR", "FAIL"]), NOW) == "critical"
    assert health(asset(0, statuses=["ERROR"]), NOW) == "warning"
    assert parse_time("2026-11-01T12:00:00Z") == NOW


def test_errors_share_a_base():
    for error in (NotFound, Conflict, InvalidTransition, EvidenceRejected):
        assert issubclass(error, DomainError)
    assert str(NotFound("Asset not found")) == "Asset not found"
    assert issubclass(InvalidTransition, Conflict)


def test_incident_transitions():
    assert apply_transition("open", "open") is False
    assert apply_transition("open", "acknowledged") is True
    assert apply_transition("acknowledged", "resolved") is True
    assert apply_transition("resolved", "resolved") is False
    for current, target in [("open", "resolved"), ("resolved", "acknowledged"), ("acknowledged", "open")]:
        with pytest.raises(InvalidTransition):
            apply_transition(current, target)


def test_publication_projection_advances_only_if_not_older():
    assert advances_projection(None, NOW) is True
    assert advances_projection((NOW - timedelta(seconds=1)).isoformat(), NOW) is True
    assert advances_projection(NOW.isoformat(), NOW) is True
    assert advances_projection((NOW + timedelta(seconds=1)).isoformat(), NOW) is False


def test_publication_cannot_be_after_clock():
    ensure_not_after_clock(NOW, NOW)
    with pytest.raises(EvidenceRejected):
        ensure_not_after_clock(NOW + timedelta(seconds=1), NOW)


GRAPH = {"graph": [
    {"id": "a", "outEdges": [{"origin": "a", "destination": "b"}]},
    {"id": "b", "outEdges": [{"origin": "b", "destination": "c"}]},
    {"id": "c", "outEdges": []},
    {"id": "d", "outEdges": []},
]}


def test_neighbourhood_expands_both_directions_by_depth():
    edges = edges_of(GRAPH["graph"])
    assert len(edges) == 2
    assert neighbourhood(edges, {"b"}, 0) == {"b"}
    assert neighbourhood(edges, {"b"}, 1) == {"a", "b", "c"}
    assert neighbourhood(edges, {"a"}, 1) == {"a", "b"}
    assert neighbourhood(edges, {"a"}, 5) == {"a", "b", "c"}
    assert neighbourhood(edges, set(), 3) == set()
