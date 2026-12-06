"""Lineage neighbourhood traversal shared by dataset and column fixture graphs."""


def edges_of(nodes):
    return [e for node in nodes for e in node["outEdges"]]


def neighbourhood(edges, seeds, depth):
    """Ids reachable from seeds within depth hops, following edges in both directions."""
    visited = set(seeds)
    for _ in range(depth):
        visited |= {e["origin"] for e in edges if e["destination"] in visited} | {e["destination"] for e in edges if e["origin"] in visited}
    return visited
