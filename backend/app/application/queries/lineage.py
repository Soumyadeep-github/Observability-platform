from ...domain.errors import NotFound
from ...domain.lineage import edges_of, neighbourhood
from ..ports import LineageFixtures, LineageSource


def _node_id(asset):
    return "dataset:" + asset["namespace"] + ":" + asset["name"]


class GetLineage:
    def __init__(self, get_state, source: LineageSource, fixtures: LineageFixtures):
        self.get_state = get_state
        self.source = source
        self.fixtures = fixtures

    def __call__(self, asset_id, depth):
        asset = next((a for a in self.get_state()["assets"] if a["id"] == (asset_id or "dashboard")), None)
        if not asset:
            raise NotFound("Asset not found")
        if self.source.configured:
            node_id = _node_id(asset)
            result = self.source.graph(node_id, depth)
            return {**result, "mode": "live", "provider": "Marquez", "coverage": "Run-derived table lineage; completeness depends on producers", "focusId": node_id}
        # Offline graph fixture only. Never build a second lineage store here.
        result = self.fixtures.dataset_graph()
        if asset_id:
            visited = neighbourhood(edges_of(result["graph"]), {_node_id(asset)}, depth)
            result["graph"] = [n for n in result["graph"] if n["id"] in visited]
        return {**result, "mode": "demo", "provider": "Marquez graph fixture", "coverage": "Sample RunEvents generated with the OpenLineage Python SDK; not live ingestion"}


class GetDatasetDetails:
    def __init__(self, get_state, source: LineageSource):
        self.get_state = get_state
        self.source = source

    def __call__(self, namespace, name):
        if self.source.configured:
            return {**self.source.dataset(namespace, name), "mode": "live", "provider": "Marquez"}
        asset = next((a for a in self.get_state()['assets'] if a['namespace'] == namespace and a['name'] == name), None)
        if not asset:
            raise NotFound("Dataset not found")
        return {"namespace": namespace, "name": name, "description": asset['description'], "fields": asset['columns'], "mode": "demo", "provider": "Sample schema"}


class GetColumnLineage:
    def __init__(self, get_state, source: LineageSource, fixtures: LineageFixtures):
        self.source = source
        self.fixtures = fixtures
        self.dataset_details = GetDatasetDetails(get_state, source)

    def __call__(self, namespace, name, field, depth):
        if self.source.configured:
            root = f"datasetField:{namespace}:{name}:{field}" if field else f"dataset:{namespace}:{name}"
            return {**self.source.column_graph(root, depth), "mode": "live", "provider": "Marquez", "coverage": "Column mappings reported by producers; absence of edges does not imply no dependency"}
        dataset = self.dataset_details(namespace, name)
        if field and not any(c['name'] == field for c in dataset['fields']):
            raise NotFound("Column not found")
        graph = self.fixtures.column_graph()
        seeds = {n['id'] for n in graph['graph'] if n['data']['namespace'] == namespace and n['data']['dataset'] == name and (not field or n['data']['field'] == field)}
        visited = neighbourhood(edges_of(graph['graph']), seeds, depth)
        graph['graph'] = [n for n in graph['graph'] if n['id'] in visited]
        return {**graph, "mode": "demo", "provider": "Explicit OpenLineage columnLineage facet fixtures", "coverage": "Illustrative column mappings from SDK-generated facets; not discovered from real queries"}
