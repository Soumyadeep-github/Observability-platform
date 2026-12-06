from dataclasses import dataclass
from typing import Any, Dict

from ..ports import LineageSource


@dataclass(frozen=True)
class ForwardRunEvent:
    payload: Dict[str, Any]


class ForwardRunEventHandler:
    """Forwards an already-validated RunEvent. The acknowledgment is the upstream's, never invented here."""

    def __init__(self, source: LineageSource):
        self.source = source

    def __call__(self, command: ForwardRunEvent) -> None:
        self.source.forward_event(command.payload)
