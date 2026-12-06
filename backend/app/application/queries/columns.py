from ...domain.columns import project_columns


class ListColumns:
    def __init__(self, get_state):
        self.get_state = get_state

    def __call__(self, q, status, alerts_only):
        query = q.strip().lower()
        rows = [c for c in project_columns(self.get_state())
                if query in (c['namespace'] + ' ' + c['dataset'] + ' ' + c['name'] + ' ' + c['owner']).lower()
                and (status == 'all' or c['health'] == status) and (not alerts_only or c['alerts'])]
        return {'columns': rows, 'mode': 'demo', 'coverage': 'Quality health uses explicitly scoped sample checks; table freshness is not inherited'}
