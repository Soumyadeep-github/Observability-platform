"""Command handlers against in-memory fakes: no SQLite, FastAPI or HTTP."""
from datetime import timedelta

import pytest

from app.application.commands.forward_run_event import ForwardRunEvent, ForwardRunEventHandler
from app.application.commands.ingest_publication import IngestPublication, IngestPublicationHandler
from app.application.commands.reset_demo import ResetDemo, ResetDemoHandler
from app.application.commands.transition_incident import TransitionIncident, TransitionIncidentHandler
from app.application.errors import UpstreamError
from app.domain.errors import Conflict, EvidenceRejected, InvalidTransition, NotFound
from tests.fakes import NOW, FakeLineageSource, FixedClock, InMemoryRepository


def publication(event_id="e1", asset_id="a", published_at=NOW):
    return IngestPublication(event_id=event_id, asset_id=asset_id, published_at=published_at, evidence_kind="sink_commit")


@pytest.fixture
def repo():
    return InMemoryRepository()


@pytest.fixture
def ingest(repo):
    return IngestPublicationHandler(repo, FixedClock())


def asset(repo, id_="a"):
    return next(a for a in repo.state["assets"] if a["id"] == id_)


def test_ingest_appends_evidence_history_and_advances_projection(ingest, repo):
    outcome = ingest(publication())
    assert (outcome.event_id, outcome.duplicate) == ("e1", False)
    assert asset(repo)["publishedAt"] == NOW.isoformat()
    assert [k for k, _ in repo.records] == ["publication"]
    assert set(repo.publications) == {"e1"}


def test_ingest_first_publication_enables_monitor(ingest, repo):
    asset(repo, "dashboard")["monitorAvailable"] = False
    ingest(publication(asset_id="dashboard"))
    assert asset(repo, "dashboard")["monitorAvailable"] is True


def test_duplicate_is_idempotent(ingest, repo):
    ingest(publication())
    outcome = ingest(publication())
    assert outcome.duplicate is True
    assert len(repo.records) == 1


def test_event_id_reuse_with_different_evidence_conflicts(ingest, repo):
    ingest(publication())
    with pytest.raises(Conflict, match="already used"):
        ingest(publication(published_at=NOW - timedelta(minutes=1)))


def test_late_evidence_is_recorded_but_does_not_move_projection(ingest, repo):
    ingest(publication())
    ingest(publication(event_id="e2", published_at=NOW - timedelta(minutes=5)))
    assert asset(repo)["publishedAt"] == NOW.isoformat()
    assert len(repo.records) == 2


def test_rejections_write_nothing(ingest, repo):
    with pytest.raises(NotFound, match="Asset not found"):
        ingest(publication(asset_id="nope"))
    with pytest.raises(EvidenceRejected):
        ingest(publication(published_at=NOW + timedelta(seconds=1)))
    assert repo.records == [] and repo.publications == {}


def test_transition_incident(repo):
    transition = TransitionIncidentHandler(repo)
    transition(TransitionIncident("INC-1", "acknowledged"))
    transition(TransitionIncident("INC-1", "acknowledged"))  # no-op, no extra history
    assert repo.state["incidents"][0]["state"] == "acknowledged"
    assert repo.records == [("incident", {"id": "INC-1", "state": "acknowledged"})]
    transition(TransitionIncident("INC-1", "resolved"))
    assert len(repo.records) == 2


def test_transition_errors(repo):
    transition = TransitionIncidentHandler(repo)
    with pytest.raises(NotFound, match="Incident not found"):
        transition(TransitionIncident("nope", "resolved"))
    with pytest.raises(InvalidTransition):
        transition(TransitionIncident("INC-1", "resolved"))
    assert repo.records == []


def test_reset_restores_seed_and_clears_evidence(ingest, repo):
    ingest(publication())
    TransitionIncidentHandler(repo)(TransitionIncident("INC-1", "acknowledged"))
    ResetDemoHandler(repo)(ResetDemo())
    assert repo.state == repo.seed and repo.records == [] and repo.publications == {}


def test_forward_run_event_delegates_to_source():
    source = FakeLineageSource(configured=True)
    ForwardRunEventHandler(source)(ForwardRunEvent({"eventType": "COMPLETE"}))
    assert source.calls == [("forward_event", {"eventType": "COMPLETE"})]


def test_forward_run_event_propagates_upstream_errors():
    handler = ForwardRunEventHandler(FakeLineageSource(error=UpstreamError(503, "x")))
    with pytest.raises(UpstreamError):
        handler(ForwardRunEvent({}))
