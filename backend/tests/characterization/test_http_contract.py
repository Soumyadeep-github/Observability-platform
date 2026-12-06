"""Golden snapshots of the externally visible HTTP contract (demo mode).

Regenerate with UPDATE_GOLDEN=1 only when a behaviour change is intended.
"""
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app, SEED

GOLDEN = Path(__file__).with_name("golden")
UPDATE = os.environ.get("UPDATE_GOLDEN") == "1"
RUN_EVENT = json.loads((Path(__file__).parents[2] / "app/adapters/fixtures/demo_openlineage.json").read_text())[0]


def snap(name, response, strip=()):
    body = response.json()
    if isinstance(body, dict):
        body = {k: v for k, v in body.items() if k not in strip}
    actual = {"status": response.status_code, "body": body}
    path = GOLDEN / (name + ".json")
    text = json.dumps(actual, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if UPDATE:
        path.write_text(text)
        return
    assert path.exists(), "missing golden file %s; run with UPDATE_GOLDEN=1" % path.name
    assert json.loads(path.read_text()) == actual, name


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("MARQUEZ_URL", raising=False)
    with TestClient(create_app(tmp_path / "x.sqlite3")) as client:
        yield client


def pub(**overrides):
    return {"eventId": "commit-1", "assetId": "orders", "publishedAt": SEED["now"], "evidenceKind": "sink_commit", **overrides}


def test_read_endpoints(client):
    snap("health", client.get("/api/v1/health"))
    snap("state_initial", client.get("/api/v1/state"))
    snap("assets", client.get("/api/v1/assets"))
    snap("assets_filtered", client.get("/api/v1/assets", params={"q": "finance", "status": "critical"}))
    snap("asset_orders", client.get("/api/v1/assets/orders"))
    snap("columns", client.get("/api/v1/columns"))
    snap("columns_alerts_only", client.get("/api/v1/columns", params={"alerts_only": "true"}))
    snap("lineage", client.get("/api/v1/lineage"))
    snap("lineage_orders_depth1", client.get("/api/v1/lineage", params={"asset_id": "orders", "depth": 1}))
    ds = {"namespace": "analytics.commerce", "name": "fct_orders"}
    snap("dataset_details", client.get("/api/v1/dataset-details", params=ds))
    snap("column_lineage", client.get("/api/v1/column-lineage", params=ds))
    snap("column_lineage_field", client.get("/api/v1/column-lineage", params={**ds, "field": "id"}))
    snap("history_empty", client.get("/api/v1/history"))


def test_command_sequence(client):
    first = client.post("/api/v1/publications", json=pub())
    snap("publish_valid", first, strip=("state",))
    assert first.json()["state"] == client.get("/api/v1/state").json()
    dup = client.post("/api/v1/publications", json=pub())
    snap("publish_duplicate", dup, strip=("state",))
    assert dup.json()["state"] == client.get("/api/v1/state").json()
    for state in ("acknowledged", "resolved"):
        resp = client.patch("/api/v1/incidents/INC-1042", json={"state": state})
        assert resp.status_code == 200
        assert resp.json() == client.get("/api/v1/state").json()
    snap("history_after_commands", client.get("/api/v1/history"))
    snap("state_after_commands", client.get("/api/v1/state"))
    reset = client.post("/api/v1/demo/reset")
    snap("state_after_reset", reset)
    assert client.get("/api/v1/state").json() == reset.json()
    assert reset.json() == json.loads((GOLDEN / "state_initial.json").read_text())["body"]
    assert client.get("/api/v1/history").json() == []


def test_error_responses(client):
    ds = {"namespace": "analytics.commerce", "name": "fct_orders"}
    snap("err_unknown_asset", client.get("/api/v1/assets/missing"))
    snap("err_unknown_incident", client.patch("/api/v1/incidents/INC-0", json={"state": "acknowledged"}))
    snap("err_invalid_transition", client.patch("/api/v1/incidents/INC-1042", json={"state": "resolved"}))
    client.post("/api/v1/publications", json=pub())
    snap("err_conflicting_event", client.post("/api/v1/publications", json=pub(assetId="revenue")))
    snap("err_publication_after_clock", client.post("/api/v1/publications", json=pub(eventId="late", publishedAt="2027-01-01T00:00:00Z")))
    snap("err_unknown_column", client.get("/api/v1/column-lineage", params={**ds, "field": "nope"}))
    snap("err_lineage_unconfigured", client.post("/api/v1/lineage", json=RUN_EVENT))
