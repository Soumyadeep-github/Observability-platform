from app.domain.columns import project_columns

STATE = {"assets": [{"id": "x", "name": "t", "namespace": "n", "owner": "o", "source": "s", "monitorAvailable": True,
                     "columns": [{"name": "c1"}, {"name": "c2"}, {"name": "c3"}],
                     "checks": [{"column": "c1", "status": "FAIL"}, {"column": "c2", "status": "ERROR"}]}],
         "incidents": [{"assetId": "x", "column": "c1", "state": "open"}, {"assetId": "x", "column": "c1", "state": "resolved"}]}


def test_projection_by_check_status_and_alerts():
    rows = {r["name"]: r for r in project_columns(STATE)}
    assert [rows[k]["health"] for k in ("c1", "c2", "c3")] == ["critical", "warning", "unknown"]
    assert len(rows["c1"]["alerts"]) == 1
    assert rows["c1"]["id"] == "x:c1"


def test_collector_unavailable_is_unknown():
    state = {**STATE, "assets": [{**STATE["assets"][0], "monitorAvailable": False}]}
    assert {r["health"] for r in project_columns(state)} == {"unknown"}
