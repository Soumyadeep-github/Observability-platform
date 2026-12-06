from dataclasses import dataclass

from ..ports import StateRepository


@dataclass(frozen=True)
class ResetDemo:
    pass


class ResetDemoHandler:
    def __init__(self, repository: StateRepository):
        self.repository = repository

    def __call__(self, command: ResetDemo) -> None:
        with self.repository.transaction() as tx:
            tx.reset()
