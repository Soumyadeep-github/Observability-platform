from dataclasses import dataclass

from ...domain.errors import NotFound
from ...domain.incidents import apply_transition
from ..ports import StateRepository


@dataclass(frozen=True)
class TransitionIncident:
    incident_id: str
    state: str


@dataclass(frozen=True)
class IncidentOutcome:
    incident_id: str
    changed: bool


class TransitionIncidentHandler:
    def __init__(self, repository: StateRepository):
        self.repository = repository

    def __call__(self, command: TransitionIncident) -> IncidentOutcome:
        with self.repository.transaction() as tx:
            state = tx.load_state()
            incident = next((i for i in state["incidents"] if i["id"] == command.incident_id), None)
            if not incident:
                raise NotFound("Incident not found")
            if not apply_transition(incident["state"], command.state):
                return IncidentOutcome(command.incident_id, False)
            incident["state"] = command.state
            tx.add_history("incident", {"id": command.incident_id, "state": command.state})
            tx.save_state(state)
            return IncidentOutcome(command.incident_id, True)
