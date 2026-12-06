"""Offline demo data: seed state and the lineage / column-lineage fixture graphs."""
import copy
import json
from pathlib import Path

HERE = Path(__file__).parent


def _load(name):
    return json.loads((HERE / name).read_text())


SEED = _load("demo_seed.json")
DEMO_GRAPH = _load("demo_lineage.json")
DEMO_COLUMNS = _load("demo_columns.json")
DEMO_EVENTS = _load("demo_openlineage.json")


class DemoLineage:
    """Implements the LineageFixtures port; each call returns a fresh copy."""

    def dataset_graph(self):
        return copy.deepcopy(DEMO_GRAPH)

    def column_graph(self):
        return copy.deepcopy(DEMO_COLUMNS)
