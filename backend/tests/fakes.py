"""In-memory fakes for application ports."""
import copy
from contextlib import contextmanager
from datetime import datetime, timezone

from app.application.errors import UpstreamError

NOW = datetime(2026, 11, 1, 12, 0, 0, tzinfo=timezone.utc)


def sample_state():
    def asset(id_, published, **extra):
        return {"id": id_, "name": "t_" + id_, "namespace": "ns", "owner": "o", "source": "s", "description": "d",
                "freshnessMinutes": 60, "monitorAvailable": True, "publishedAt": published,
                "checks": [], "columns": [{"name": "id", "type": "STRING", "nullable": False}], **extra}
    return {"now": NOW.isoformat(), "assets": [asset("a", "2026-11-01T11:30:00+00:00"), asset("dashboard", None)],
            "incidents": [{"id": "INC-1", "assetId": "a", "state": "open"}]}


class FixedClock:
    def __init__(self, now=NOW):
        self._now = now

    def now(self):
        return self._now


class InMemoryRepository:
    """Snapshot/rollback semantics: an exception inside transaction() discards its writes."""

    def __init__(self, state=None):
        self.seed = copy.deepcopy(state or sample_state())
        self.state = copy.deepcopy(self.seed)
        self.publications = {}
        self.records = []

    @contextmanager
    def transaction(self):
        snapshot = copy.deepcopy((self.state, self.publications, self.records))
        try:
            yield _Tx(self)
        except BaseException:
            self.state, self.publications, self.records = snapshot
            raise

    def load_state(self):
        return copy.deepcopy(self.state)

    def history(self, limit):
        return [{"id": i + 1, "kind": k, "data": d} for i, (k, d) in enumerate(self.records)][::-1][:limit]

    def ping(self):
        pass


class _Tx:
    def __init__(self, repo):
        self.repo = repo

    def load_state(self):
        return copy.deepcopy(self.repo.state)

    def save_state(self, state):
        self.repo.state = copy.deepcopy(state)

    def find_publication(self, event_id):
        return self.repo.publications.get(event_id)

    def add_publication(self, event_id, canonical):
        self.repo.publications[event_id] = canonical

    def add_history(self, kind, payload):
        self.repo.records.append((kind, copy.deepcopy(payload)))

    def reset(self):
        self.repo.state = copy.deepcopy(self.repo.seed)
        self.repo.publications = {}
        self.repo.records = []


class FakeLineageSource:
    def __init__(self, configured=False, error=None):
        self.configured = configured
        self.error = error
        self.calls = []

    def _call(self, name, *args):
        self.calls.append((name,) + args)
        if self.error:
            raise self.error
        return {"called": name, "args": list(args)}

    def graph(self, node_id, depth):
        return {"graph": [], **self._call("graph", node_id, depth)}

    def dataset(self, namespace, name):
        return {"namespace": namespace, "name": name, "fields": [], **self._call("dataset", namespace, name)}

    def column_graph(self, node_id, depth):
        return {"graph": [], **self._call("column_graph", node_id, depth)}

    def forward_event(self, payload):
        return self._call("forward_event", payload)


class FakeFixtures:
    def __init__(self):
        edge = lambda o, d: {"origin": o, "destination": d}
        self._dataset = {"graph": [
            {"id": "dataset:ns:t_a", "outEdges": [edge("dataset:ns:t_a", "job:j")]},
            {"id": "job:j", "outEdges": [edge("job:j", "dataset:ns:t_dashboard")]},
            {"id": "dataset:ns:t_dashboard", "outEdges": []},
            {"id": "dataset:ns:other", "outEdges": []},
        ]}
        field = lambda ds, f, out=(): {"id": ds + ":" + f, "data": {"namespace": "ns", "dataset": ds, "field": f},
                                       "outEdges": [edge(ds + ":" + f, o) for o in out]}
        self._columns = {"graph": [field("t_a", "id", ["t_dashboard:id"]), field("t_dashboard", "id"), field("other", "x")]}

    def dataset_graph(self):
        return copy.deepcopy(self._dataset)

    def column_graph(self):
        return copy.deepcopy(self._columns)


def upstream(status=503, message="down"):
    return UpstreamError(status, message)
