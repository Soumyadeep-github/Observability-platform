from ...domain.health import health
from ..ports import Clock, StateRepository


class CheckReadiness:
    def __init__(self, repository: StateRepository):
        self.repository = repository

    def __call__(self):
        self.repository.ping()


class GetState:
    def __init__(self, repository: StateRepository, clock: Clock):
        self.repository = repository
        self.clock = clock

    def __call__(self):
        state = self.repository.load_state()
        now = self.clock.now()
        for asset in state["assets"]:
            asset["health"] = health(asset, now)
        state["mode"] = "demo"
        return state
