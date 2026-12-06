"""Composition root: build adapters, wire handlers, create the app. No routes or business logic here.

SQLite and a fixed demo clock deliberately replace the production PostgreSQL
queue and scheduler. No connectors or production authentication are implemented.
"""
import os
from pathlib import Path

from .adapters.clock import FixedDemoClock
from .adapters.fixtures import SEED, DemoLineage
from .adapters.http.api import Handlers, create_http_app
from .adapters.marquez.gateway import MarquezGateway
from .adapters.sqlite.repository import SqliteRepository
from .application.commands.forward_run_event import ForwardRunEventHandler
from .application.commands.ingest_publication import IngestPublicationHandler
from .application.commands.reset_demo import ResetDemoHandler
from .application.commands.transition_incident import TransitionIncidentHandler
from .application.queries.assets import GetAsset, ListAssets
from .application.queries.columns import ListColumns
from .application.queries.history import GetHistory
from .application.queries.lineage import GetColumnLineage, GetDatasetDetails, GetLineage
from .application.queries.state import CheckReadiness, GetState

__all__ = ["create_app", "SEED"]


def create_app(db_path=None, marquez_gateway=None):
    path = db_path or os.environ.get("OBSERVABILITY_DB", Path(__file__).parents[1] / "demo.sqlite3")
    repository = SqliteRepository(path, SEED)
    clock = FixedDemoClock(SEED["now"])
    source = marquez_gateway or MarquezGateway(os.environ.get("MARQUEZ_URL"))
    fixtures = DemoLineage()

    get_state = GetState(repository, clock)
    handlers = Handlers(
        ingest_publication=IngestPublicationHandler(repository, clock),
        transition_incident=TransitionIncidentHandler(repository),
        reset_demo=ResetDemoHandler(repository),
        forward_run_event=ForwardRunEventHandler(source),
        check_readiness=CheckReadiness(repository),
        get_state=get_state,
        list_assets=ListAssets(get_state),
        get_asset=GetAsset(get_state),
        list_columns=ListColumns(get_state),
        get_lineage=GetLineage(get_state, source, fixtures),
        get_dataset_details=GetDatasetDetails(get_state, source),
        get_column_lineage=GetColumnLineage(get_state, source, fixtures),
        get_history=GetHistory(repository),
    )
    return create_http_app(handlers, Path(__file__).parents[2] / "frontend" / "dist")
