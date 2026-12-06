"""Incident lifecycle: open -> acknowledged -> resolved; resolved is final."""
from .errors import InvalidTransition

ALLOWED = {("open", "acknowledged"), ("acknowledged", "resolved")}


def apply_transition(current, target):
    """Return True if the state changes, False for a no-op; raise if the move is not allowed."""
    if current == target:
        return False
    if (current, target) not in ALLOWED:
        raise InvalidTransition("Acknowledge an open incident before resolving it; resolved incidents are final")
    return True
