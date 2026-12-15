"""Lesson 01-04: Graphs, Shortest Paths & Dependency Resolution (starter).

``DiGraph`` storage is fully working. The algorithms (cycle finding,
topological sort, SCCs, condensation, Dijkstra, A*) are stubs raising
``NotImplementedError`` for you to implement.
"""

from __future__ import annotations

from typing import Any, Hashable


class CycleError(ValueError):
    """Raised when a topological order is requested for a cyclic graph.

    Attributes:
        cycle: Witness cycle as a list of nodes WITHOUT repeating the
            start at the end, e.g. ``["a", "b", "c"]`` meaning
            ``a -> b -> c -> a``. ``[]`` when no witness is available.
    """

    def __init__(self, message: str = "graph contains a cycle", cycle: list | None = None) -> None:
        # Allow CycleError(["a", "b"]) as a convenience.
        if isinstance(message, (list, tuple)) and cycle is None:
            cycle = list(message)  # type: ignore[arg-type]
            message = "graph contains a cycle"
        super().__init__(message)
        self.cycle: list = list(cycle) if cycle is not None else []


def _sorted_nodes(nodes: Any) -> list:
    """Sort nodes naturally; fall back to ``repr`` for incomparable mixes."""
    items = list(nodes)
    try:
        return sorted(items)
    except TypeError:
        return sorted(items, key=repr)


class DiGraph:
    """Directed weighted graph with adjacency-dict storage.

    Nodes are hashable and, within one graph, mutually comparable
    (e.g. all ``str``, all ``int``, or all ``(x, y)`` tuples) so that
    iteration can be deterministic. ``add_edge`` auto-adds its
    endpoints. Any weight is allowed in storage; shortest-path
    algorithms validate non-negativity themselves. Adding the same
    edge again overwrites its weight.
    """

    def __init__(self) -> None:
        self._adj: dict[Any, dict[Any, float]] = {}

    def add_node(self, n: Hashable) -> None:
        self._adj.setdefault(n, {})

    def add_edge(self, u: Hashable, v: Hashable, weight: float = 1.0) -> None:
        """Add edge ``u -> v`` (auto-adding endpoints) with ``weight``."""
        self.add_node(u)
        self.add_node(v)
        self._adj[u][v] = float(weight)

    def nodes(self) -> list:
        """All nodes as a deterministically sorted list."""
        return _sorted_nodes(self._adj.keys())

    def neighbors(self, u: Hashable) -> list:
        """``[(v, weight), ...]`` for edges ``u -> v``, sorted by ``v``.

        Raises ``KeyError`` if ``u`` is not in the graph.
        """
        if u not in self._adj:
            raise KeyError(u)
        return [(v, self._adj[u][v]) for v in _sorted_nodes(self._adj[u].keys())]

    def out_edges(self, u: Hashable | None = None) -> list:
        """Edges out of ``u`` as ``[(v, weight), ...]`` sorted by ``v``.

        With no argument, return all edges as ``[(u, v, weight), ...]``
        sorted by ``(u, v)``.
        """
        if u is not None:
            return self.neighbors(u)
        edges = []
        for node in self.nodes():
            for v, w in self.neighbors(node):
                edges.append((node, v, w))
        return edges

    def __contains__(self, n: object) -> bool:
        return n in self._adj

    def __len__(self) -> int:
        return len(self._adj)

    def __iter__(self):  # type: ignore[no-untyped-def]
        return iter(self.nodes())


def find_cycle(g: DiGraph) -> list | None:
    """Return a witness cycle ``[v0, ...]`` (last -> first edge exists,
    start not repeated) or ``None`` if ``g`` is a DAG. Deterministic."""
    raise NotImplementedError("TODO: implement find_cycle")


def topological_sort(g: DiGraph) -> list:
    """Deterministic Kahn order (smallest ready node first).

    Raises :class:`CycleError` (with ``.cycle`` witness) if cyclic.
    """
    raise NotImplementedError("TODO: implement topological_sort")


def strongly_connected_components(g: DiGraph) -> list:
    """Tarjan SCCs: each component sorted, components sorted by first
    element, so the output is fully deterministic."""
    raise NotImplementedError("TODO: implement strongly_connected_components")


def condensation(g: DiGraph) -> DiGraph:
    """DAG of SCCs. Node ``i`` is component ``i`` of
    :func:`strongly_connected_components`; edges are deduplicated,
    unweighted (1.0), with no self-loops."""
    raise NotImplementedError("TODO: implement condensation")


def dijkstra(g: DiGraph, source: Hashable) -> tuple[dict, dict]:
    """``(dist, prev)`` for all nodes: ``dist`` has ``inf`` for
    unreachable nodes; ``prev`` covers only reached nodes with
    ``prev[source] is None``. ``ValueError`` if ``source`` is missing
    or any edge weight is negative."""
    raise NotImplementedError("TODO: implement dijkstra")


def shortest_path(g: DiGraph, source: Hashable, target: Hashable) -> tuple[float, list]:
    """``(distance, path)``; ``(inf, [])`` if unreachable.
    ``ValueError`` on missing source/target or negative weights."""
    raise NotImplementedError("TODO: implement shortest_path")


def astar(g: DiGraph, source: Hashable, target: Hashable, heuristic) -> tuple[float, list]:
    """A* with admissible ``heuristic(node) -> float``; same returns
    and validation as :func:`shortest_path`."""
    raise NotImplementedError("TODO: implement astar")
