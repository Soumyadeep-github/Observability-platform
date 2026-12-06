"""FastAPI edge: routes call command handlers and query handlers, and map errors to HTTP statuses."""
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from ...application.commands.forward_run_event import ForwardRunEvent
from ...application.commands.ingest_publication import IngestPublication
from ...application.commands.reset_demo import ResetDemo
from ...application.commands.transition_incident import TransitionIncident
from ...application.errors import UpstreamError
from ...domain.errors import Conflict, DomainError, EvidenceRejected, NotFound
from .schemas import IncidentUpdate, Publication, RunEventEnvelope

HealthFilter = Literal["all", "healthy", "warning", "critical", "unknown"]


@dataclass
class Handlers:
    """Command and query handlers the routes call. Built by the composition root."""
    ingest_publication: Callable
    transition_incident: Callable
    reset_demo: Callable
    forward_run_event: Callable
    check_readiness: Callable
    get_state: Callable
    list_assets: Callable
    get_asset: Callable
    list_columns: Callable
    get_lineage: Callable
    get_dataset_details: Callable
    get_column_lineage: Callable
    get_history: Callable


def _status(error: DomainError) -> int:
    if isinstance(error, NotFound):
        return 404
    if isinstance(error, Conflict):
        return 409
    if isinstance(error, EvidenceRejected):
        return 422
    return 400


def create_http_app(h: Handlers, frontend_dist: Optional[Path] = None) -> FastAPI:
    app = FastAPI(title="Signal Observability POC", version="1.1.0",
                  description="Local demo: fixed clock, SQLite persistence, no live connectors or authentication.")

    @app.exception_handler(DomainError)
    async def domain_error(_request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=_status(exc))

    @app.exception_handler(UpstreamError)
    async def upstream_error(_request, exc):
        return JSONResponse({"detail": exc.message}, status_code=exc.status)

    @app.get("/api/v1/health")
    def readiness():
        h.check_readiness()
        return {"status": "ok", "mode": "demo"}

    @app.get("/api/v1/state")
    def get_state():
        return h.get_state()

    @app.get("/api/v1/assets")
    def list_assets(q: str = Query("", max_length=200), status: HealthFilter = "all"):
        return h.list_assets(q, status)

    @app.get("/api/v1/columns")
    def list_columns(q: str = Query("", max_length=200), status: HealthFilter = "all", alerts_only: bool = False):
        return h.list_columns(q, status, alerts_only)

    @app.get("/api/v1/assets/{asset_id}")
    def get_asset(asset_id: str):
        return h.get_asset(asset_id)

    @app.post("/api/v1/publications")
    def publish(event: Publication):
        outcome = h.ingest_publication(IngestPublication(event.eventId, event.assetId, event.publishedAt, event.evidenceKind))
        return {"eventId": outcome.event_id, "duplicate": outcome.duplicate, "state": h.get_state()}

    @app.patch("/api/v1/incidents/{incident_id}")
    def update_incident(incident_id: str, update: IncidentUpdate):
        h.transition_incident(TransitionIncident(incident_id, update.state))
        return h.get_state()

    @app.get("/api/v1/lineage")
    def lineage(asset_id: str = Query("", max_length=128), depth: int = Query(6, ge=1, le=10)):
        return h.get_lineage(asset_id, depth)

    @app.get("/api/v1/dataset-details")
    def dataset_details(namespace: str = Query(..., min_length=1, max_length=1024), name: str = Query(..., min_length=1, max_length=1024)):
        return h.get_dataset_details(namespace, name)

    @app.get("/api/v1/column-lineage")
    def column_lineage(namespace: str = Query(..., min_length=1, max_length=1024), name: str = Query(..., min_length=1, max_length=1024), field: str = Query("", max_length=1024), depth: int = Query(6, ge=1, le=10)):
        return h.get_column_lineage(namespace, name, field, depth)

    @app.post("/api/v1/lineage")
    async def ingest_lineage(request: Request):
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 1_000_000:
                raise HTTPException(413, "OpenLineage event exceeds the POC limit")
        try:
            payload = json.loads(body)
            RunEventEnvelope.model_validate(payload)
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, "Expected an OpenLineage RunEvent envelope") from exc
        # Acknowledgment follows the upstream Marquez response; no invented local receipt.
        await run_in_threadpool(h.forward_run_event, ForwardRunEvent(payload))
        return {"status": "forwarded", "provider": "Marquez"}

    @app.get("/api/v1/history")
    def history(limit: int = Query(50, ge=1, le=100)):
        return h.get_history(limit)

    @app.post("/api/v1/demo/reset")
    def reset():
        h.reset_demo(ResetDemo())
        return h.get_state()

    if frontend_dist is not None and frontend_dist.is_dir():
        app.mount("/assets", StaticFiles(directory=frontend_dist / "assets"), name="frontend-assets")

        @app.get("/", include_in_schema=False)
        def frontend():
            return FileResponse(frontend_dist / "index.html")

    return app
