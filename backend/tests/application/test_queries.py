"""Query handlers against in-memory fakes. Queries never write."""
import pytest

from app.application.errors import UpstreamError
from app.application.queries.assets import GetAsset, ListAssets
from app.application.queries.columns import ListColumns
from app.application.queries.history import GetHistory
from app.application.queries.lineage import GetColumnLineage, GetDatasetDetails, GetLineage
from app.application.queries.state import CheckReadiness, GetState
from app.domain.errors import NotFound
from tests.fakes import FakeFixtures, FakeLineageSource, FixedClock, InMemoryRepository


@pytest.fixture
def repo():
    return InMemoryRepository()


@pytest.fixture
def get_state(repo):
    return GetState(repo, FixedClock())


def test_get_state_presents_health_and_mode(get_state, repo):
    before = repo.load_state()
    state = get_state()
    assert state["mode"] == "demo"
    assert {a["id"]: a["health"] for a in state["assets"]} == {"a": "healthy", "dashboard": "unknown"}
    assert repo.load_state() == before  # nothing persisted


def test_readiness_pings(repo):
    CheckReadiness(repo)()


def test_list_assets_filters(get_state):
    lst = ListAssets(get_state)
    assert [a["id"] for a in lst("", "all")] == ["a", "dashboard"]
    assert [a["id"] for a in lst("  T_DASH ", "all")] == ["dashboard"]
    assert [a["id"] for a in lst("", "unknown")] == ["dashboard"]


def test_get_asset(get_state):
    assert GetAsset(get_state)("a")["health"] == "healthy"
    with pytest.raises(NotFound, match="Asset not found"):
        GetAsset(get_state)("zzz")


def test_list_columns(get_state):
    result = ListColumns(get_state)("", "all", False)
    assert result["mode"] == "demo" and len(result["columns"]) == 2
    assert ListColumns(get_state)("", "healthy", True)["columns"] == []


def test_history(repo):
    with repo.transaction() as tx:
        tx.add_history("incident", {"id": "x"})
    assert GetHistory(repo)(50) == [{"id": 1, "kind": "incident", "data": {"id": "x"}}]


def test_lineage_demo_whole_graph_and_focus(get_state):
    query = GetLineage(get_state, FakeLineageSource(), FakeFixtures())
    whole = query("", 6)
    assert whole["mode"] == "demo" and len(whole["graph"]) == 4  # defaults to "dashboard" but no trimming
    focused = query("a", 1)
    assert {n["id"] for n in focused["graph"]} == {"dataset:ns:t_a", "job:j"}
    with pytest.raises(NotFound):
        query("zzz", 1)


def test_lineage_live(get_state):
    source = FakeLineageSource(configured=True)
    result = GetLineage(get_state, source, FakeFixtures())("a", 3)
    assert source.calls == [("graph", "dataset:ns:t_a", 3)]
    assert (result["mode"], result["provider"], result["focusId"]) == ("live", "Marquez", "dataset:ns:t_a")


def test_lineage_live_errors_propagate(get_state):
    with pytest.raises(UpstreamError):
        GetLineage(get_state, FakeLineageSource(configured=True, error=UpstreamError(503, "x")), FakeFixtures())("a", 3)


def test_dataset_details(get_state):
    demo = GetDatasetDetails(get_state, FakeLineageSource())("ns", "t_a")
    assert demo["provider"] == "Sample schema" and demo["fields"][0]["name"] == "id"
    with pytest.raises(NotFound, match="Dataset not found"):
        GetDatasetDetails(get_state, FakeLineageSource())("ns", "zzz")
    live = GetDatasetDetails(get_state, FakeLineageSource(configured=True))("ns", "t_a")
    assert live["mode"] == "live"


def test_column_lineage_demo(get_state):
    query = GetColumnLineage(get_state, FakeLineageSource(), FakeFixtures())
    assert {n["id"] for n in query("ns", "t_a", "", 1)["graph"]} == {"t_a:id", "t_dashboard:id"}
    assert {n["id"] for n in query("ns", "t_a", "id", 0)["graph"]} == {"t_a:id"}
    with pytest.raises(NotFound, match="Column not found"):
        query("ns", "t_a", "nope", 1)
    with pytest.raises(NotFound, match="Dataset not found"):
        query("ns", "zzz", "", 1)


def test_column_lineage_live_roots(get_state):
    source = FakeLineageSource(configured=True)
    query = GetColumnLineage(get_state, source, FakeFixtures())
    query("ns", "t_a", "id", 2)
    query("ns", "t_a", "", 2)
    assert [c[1] for c in source.calls] == ["datasetField:ns:t_a:id", "dataset:ns:t_a"]
