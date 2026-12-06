"""Publication evidence rules."""
from .errors import EvidenceRejected
from .health import parse_time


def ensure_not_after_clock(published_at, now):
    if published_at > now:
        raise EvidenceRejected("Publication cannot be after the fixed demo clock")


def advances_projection(current_published_at, published_at):
    """Late evidence never moves the projection backwards; equal timestamps do advance."""
    return not current_published_at or published_at >= parse_time(current_published_at)
