"""Characterize branches the main suite does not reach."""
import app.main as main
from app.domain.health import health
from fastapi.testclient import TestClient


def _asset(published_at):
    return {"monitorAvailable": True, "publishedAt": published_at, "freshnessMinutes": 60, "checks": []}


def test_health_is_unknown_when_published_after_now():
    assert health(_asset("2026-11-01T12:00:01Z"), "2026-11-01T12:00:00Z") == "unknown"
    assert health(_asset("2026-11-01T12:00:00Z"), "2026-11-01T12:00:00Z") == "healthy"


def test_root_serves_index_html_when_frontend_dist_exists(tmp_path, monkeypatch):
    # create_app derives the dist dir from main.__file__; point it at a fake tree.
    dist = tmp_path / "frontend" / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>characterization-index</html>")
    monkeypatch.setattr(main, "__file__", str(tmp_path / "backend" / "app" / "main.py"))
    with TestClient(main.create_app(tmp_path / "x.sqlite3")) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert "characterization-index" in response.text
    assert response.headers["content-type"].startswith("text/html")
