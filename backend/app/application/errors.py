"""Application-level errors that are not domain rules."""


class UpstreamError(Exception):
    """A lineage provider failed or refused a request. `status` is the HTTP status to surface."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message
