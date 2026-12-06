"""Fixed demo clock. The demo deliberately never advances."""
from datetime import datetime


class FixedDemoClock:
    def __init__(self, now: str):
        self._now = datetime.fromisoformat(now.replace("Z", "+00:00"))

    def now(self):
        return self._now
