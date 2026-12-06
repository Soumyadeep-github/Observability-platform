"""Domain errors. Adapters map them to transport-level responses."""


class DomainError(Exception):
    """Base class; the message is user-facing."""


class NotFound(DomainError):
    pass


class Conflict(DomainError):
    pass


class InvalidTransition(Conflict):
    pass


class EvidenceRejected(DomainError):
    pass
