"""Lesson 01-04: Graphs, Shortest Paths & Dependency Resolution (solution).

Adjacency-dict ``DiGraph`` plus deterministic algorithms:

- ``find_cycle``        -- iterative DFS with white/grey/black colours.
- ``topological_sort``  -- Kahn's algorithm, smallest ready node first.
- ``strongly_connected_components`` -- Tarjan's lowlink algorithm.
- ``condensation``      -- the DAG of SCCs (always acyclic).
- ``dijkstra`` / ``shortest_path`` / ``astar`` -- heap-based search.

Determinism: every traversal iterates nodes and neighbours in sorted
order, and heap entries tie-break on an insertion counter, so outputs
never depend on dict/set iteration order. Nodes within one graph must
be hashable and mutually comparable (all ``str``, all ``int``, all
``(x, y)`` tuples, ...); if a mix is truly incomparable, sorting falls
back to ``repr`` order.
"""

from __future__ import annotations

import heapq
import itertools
import sys
from typing import Any, Callable, Hashable

sys.setrecursionlimit(10000)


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


# ---------------------------------------------------------------------------
# Cycle finding: iterative DFS with colours. Grey = on the current DFS
# stack; an edge into a grey node closes a cycle, and the stack slice
# from that node is a witness.
# ---------------------------------------------------------------------------

def find_cycle(g: DiGraph) -> list | None:
    _WHITE, _GREY, _BLACK = 0, 1, 2
    colour = {n: _WHITE for n in g.nodes()}

    for start in g.nodes():
        if colour[start] != _WHITE:
            continue
        colour[start] = _GREY
        stack: list = [start]                     # grey nodes, in DFS order
        iters = [iter([v for v, _w in g.neighbors(start)])]
        while stack:
            advanced = False
            for v in iters[-1]:
                if colour[v] == _GREY:
                    # Back edge stack[-1]... -> v closes the cycle.
                    return stack[stack.index(v):]
                if colour[v] == _WHITE:
                    colour[v] = _GREY
                    stack.append(v)
                    iters.append(iter([w for w, _wt in g.neighbors(v)]))
                    advanced = True
                    break
                # BLACK: fully explored, ignore.
            if not advanced:
                colour[stack.pop()] = _BLACK
                iters.pop()
    return None


# ---------------------------------------------------------------------------
# Topological sort: Kahn's algorithm with a min-heap of ready nodes
# (ranked by sorted-node order), so ties resolve deterministically.
# ---------------------------------------------------------------------------

def topological_sort(g: DiGraph) -> list:
    indeg = {n: 0 for n in g.nodes()}
    for _u, v, _w in g.out_edges():
        indeg[v] += 1

    rank = {n: i for i, n in enumerate(g.nodes())}
    counter = itertools.count()
    ready = [(rank[n], next(counter), n) for n in g.nodes() if indeg[n] == 0]
    heapq.heapify(ready)

    order: list = []
    while ready:
        _r, _c, u = heapq.heappop(ready)
        order.append(u)
        for v, _w in g.neighbors(u):
            indeg[v] -= 1
            if indeg[v] == 0:
                heapq.heappush(ready, (rank[v], next(counter), v))

    if len(order) != len(indeg):
        raise CycleError(cycle=find_cycle(g) or [])
    return order


# ---------------------------------------------------------------------------
# Tarjan's SCC algorithm (recursive; graphs here are small).
# lowlink[v] = smallest discovery index reachable from v via tree
# edges plus at most one back edge. v roots an SCC iff lowlink[v] ==
# index[v]; the SCC is then popped off the stack.
# ---------------------------------------------------------------------------

def strongly_connected_components(g: DiGraph) -> list:
    index_of: dict[Any, int] = {}
    lowlink: dict[Any, int] = {}
    on_stack: set = set()
    stack: list = []
    counter = itertools.count()
    components: list = []

    def strongconnect(v: Hashable) -> None:
        index_of[v] = lowlink[v] = next(counter)
        stack.append(v)
        on_stack.add(v)
        for w, _wt in g.neighbors(v):
            if w not in index_of:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], index_of[w])
        if lowlink[v] == index_of[v]:
            comp = []
            while True:
                w = stack.pop()
                on_stack.discard(w)
                comp.append(w)
                if w == v:
                    break
            components.append(_sorted_nodes(comp))

    for n in g.nodes():
        if n not in index_of:
            strongconnect(n)

    # Deterministic output: components sorted by their first element.
    try:
        components.sort(key=lambda c: c[0])
    except TypeError:
        components.sort(key=lambda c: repr(c[0]))
    return components


def condensation(g: DiGraph) -> DiGraph:
    """DAG whose node ``i`` is SCC ``i`` of :func:`strongly_connected_components`.

    Edges between distinct components are deduplicated and unweighted
    (1.0); self-loops are dropped. The result is always a DAG.
    """
    comps = strongly_connected_components(g)
    comp_of: dict[Any, int] = {}
    for i, comp in enumerate(comps):
        for n in comp:
            comp_of[n] = i

    out = DiGraph()
    for i in range(len(comps)):
        out.add_node(i)
    for u, v, _w in g.out_edges():
        cu, cv = comp_of[u], comp_of[v]
        if cu != cv:
            out.add_edge(cu, cv, 1.0)   # dict storage deduplicates
    return out


# ---------------------------------------------------------------------------
# Shortest paths.
# ---------------------------------------------------------------------------

def _validate_shortest_input(g: DiGraph, source: Hashable, target: Hashable | None = None) -> None:
    if source not in g:
        raise ValueError(f"source node not in graph: {source!r}")
    if target is not None and target not in g:
        raise ValueError(f"target node not in graph: {target!r}")
    for _u, _v, w in g.out_edges():
        if w < 0:
            raise ValueError(f"negative edge weight: {w!r}")


def dijkstra(g: DiGraph, source: Hashable) -> tuple[dict, dict]:
    """Dijkstra: repeatedly settle the unsettled node with smallest
    tentative distance (valid because all weights are non-negative).

    Returns ``(dist, prev)`` where ``dist`` covers every node
    (``inf`` if unreachable) and ``prev`` covers only reached nodes,
    with ``prev[source] is None``.
    """
    _validate_shortest_input(g, source)

    dist = {n: float("inf") for n in g.nodes()}
    dist[source] = 0.0
    prev: dict[Any, Any] = {source: None}
    counter = itertools.count()
    heap: list = [(0.0, next(counter), source)]

    while heap:
        d, _c, u = heapq.heappop(heap)
        if d > dist[u]:
            continue  # stale entry superseded by a shorter path
        for v, w in g.neighbors(u):
            nd = d + w
            if nd < dist[v]:
                dist[v] = nd
                prev[v] = u
                heapq.heappush(heap, (nd, next(counter), v))
    return dist, prev


def _reconstruct(prev: dict, source: Hashable, target: Hashable) -> list:
    if target not in prev:
        return []
    path = []
    node = target
    while node is not None:
        path.append(node)
        if node == source:
            break
        node = prev.get(node)
    path.reverse()
    return path if path and path[0] == source else []


def shortest_path(g: DiGraph, source: Hashable, target: Hashable) -> tuple[float, list]:
    _validate_shortest_input(g, source, target)
    if source == target:
        return (0.0, [source])
    dist, prev = dijkstra(g, source)
    if dist[target] == float("inf"):
        return (float("inf"), [])
    return (dist[target], _reconstruct(prev, source, target))


def astar(g: DiGraph, source: Hashable, target: Hashable,
          heuristic: Callable[[Hashable], float]) -> tuple[float, list]:
    """A* search ordered by ``f = g + h``.

    ``heuristic(node)`` must be admissible (never overestimate the
    true remaining cost) for the returned distance to be optimal;
    heap ties break on an insertion counter, so equal-``f`` nodes are
    expanded in discovery order.
    """
    _validate_shortest_input(g, source, target)
    if source == target:
        return (0.0, [source])

    counter = itertools.count()
    best_g: dict[Any, float] = {source: 0.0}
    prev: dict[Any, Any] = {source: None}
    heap: list = [(float(heuristic(source)), next(counter), source, 0.0)]

    while heap:
        _f, _c, u, gu = heapq.heappop(heap)
        if gu > best_g.get(u, float("inf")):
            continue  # stale entry
        if u == target:
            return (gu, _reconstruct(prev, source, target))
        for v, w in g.neighbors(u):
            ng = gu + w
            if ng < best_g.get(v, float("inf")):
                best_g[v] = ng
                prev[v] = u
                heapq.heappush(heap, (ng + float(heuristic(v)), next(counter), v, ng))
    return (float("inf"), [])
