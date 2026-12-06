from ..ports import StateRepository


class GetHistory:
    def __init__(self, repository: StateRepository):
        self.repository = repository

    def __call__(self, limit):
        return self.repository.history(limit)
