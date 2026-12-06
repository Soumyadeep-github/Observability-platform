import json
from dataclasses import dataclass
from datetime import datetime, timezone

from ...domain.errors import Conflict, NotFound
from ...domain.publications import advances_projection, ensure_not_after_clock
from ..ports import Clock, StateRepository


@dataclass(frozen=True)
class IngestPublication:
    event_id: str
    asset_id: str
    published_at: datetime  # timezone-aware
    evidence_kind: str


@dataclass(frozen=True)
class PublicationOutcome:
    event_id: str
    duplicate: bool


class IngestPublicationHandler:
    def __init__(self, repository: StateRepository, clock: Clock):
        self.repository = repository
        self.clock = clock

    def __call__(self, command: IngestPublication) -> PublicationOutcome:
        published_at = command.published_at.astimezone(timezone.utc).isoformat()
        payload = {"eventId": command.event_id, "assetId": command.asset_id,
                   "publishedAt": published_at, "evidenceKind": command.evidence_kind}
        canonical = json.dumps(payload, sort_keys=True)
        with self.repository.transaction() as tx:
            state = tx.load_state()
            asset = next((a for a in state["assets"] if a["id"] == command.asset_id), None)
            if not asset:
                raise NotFound("Asset not found")
            ensure_not_after_clock(command.published_at, self.clock.now())
            previous = tx.find_publication(command.event_id)
            if previous is not None:
                if previous != canonical:
                    raise Conflict("Event ID already used with different evidence")
                return PublicationOutcome(command.event_id, True)
            tx.add_publication(command.event_id, canonical)
            tx.add_history("publication", payload)
            if advances_projection(asset["publishedAt"], command.published_at):
                asset["publishedAt"] = published_at
                asset["monitorAvailable"] = True
            tx.save_state(state)
            return PublicationOutcome(command.event_id, False)
