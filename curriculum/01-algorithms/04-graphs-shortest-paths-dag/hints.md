# Hints for 01-04: Graphs, Shortest Paths & Dependency Resolution

## Level 1 — Sorted Iteration Is the Determinism Contract

Everything hangs off `DiGraph.nodes()` and `DiGraph.neighbors(u)`
returning **sorted** results. If every algorithm iterates only those
accessors (never the raw dicts), determinism comes for free.

Node sorting must handle `str`, `int`, and `(x, y)` tuples: try
`sorted(items)`, and on `TypeError` fall back to `sorted(items, key=repr)`.
For "smallest ready node first" in Kahn's algorithm, precompute
`rank = {node: i for i, node in enumerate(g.nodes())}` and heap-push
`(rank[node], counter, node)` — this works even if nodes themselves
can't be heap-compared.

Write one shared `_reconstruct(prev, source, target)` helper: walk
`prev` from the target back to the source (which maps to `None`),
reversing at the end. If the target is absent from `prev`, the path
is unreachable → `(inf, [])`.

## Level 2 — Colours, In-Degrees, and Lowlink

**`find_cycle`** (iterative DFS, white/grey/black):

```python
colour = {n: WHITE for n in g.nodes()}
stack = []          # grey nodes in DFS order (the current path)
# for each white start (sorted): push it, grey it, then loop over an
# explicit iterator stack so you can resume a node's neighbours:
#   - neighbour grey  -> return stack[stack.index(neighbour):]
#   - neighbour white -> grey it, push, descend
#   - exhausted       -> pop, colour black
```

A self-loop `v -> v` meets a grey `v`, so the slice is `[v]` — correct.

**`topological_sort`** (Kahn): compute in-degrees from `out_edges()`,
heap the zero-in-degree nodes by rank, pop smallest, decrement
successors. If the emitted order is short, raise
`CycleError(cycle=find_cycle(g) or [])`.

**Tarjan SCCs**: keep `index_of`, `lowlink`, a stack, and an
`on_stack` set. On entering `v`: `index_of[v] = lowlink[v] = next(counter)`,
push `v`. For each neighbour `w`: unvisited → recurse, then
`lowlink[v] = min(lowlink[v], lowlink[w])`; on-stack → back edge,
`lowlink[v] = min(lowlink[v], index_of[w])`. If
`lowlink[v] == index_of[v]`, pop until `v` — that's one SCC.
Canonicalise at the end: sort each component, sort components by
first element (fall back to `repr` of the first element if needed).

## Level 3 — Heap Discipline for Dijkstra and A\*

**Dijkstra**: heap entries are `(dist, counter, node)` so nodes are
never compared and equal distances settle in discovery order. Skip
stale pops (`if d > dist[u]: continue`). Only relax on strict
improvement (`nd < dist[v]`) and set `prev[v] = u` there, so `prev`
ends up containing exactly the reached nodes. Validate *first*:
source missing → `ValueError`; scan **all** edges for negatives →
`ValueError` (even unreachable ones, per spec).

**A\***: heap entries are `(g + h(node), counter, node, g)`. Keep a
`best_g` dict; skip pops whose stored `g` is worse than `best_g[u]`
(stale). Return when the *target is popped* (not when first
discovered) — with an admissible heuristic that pop has optimal `g`.
Don't permanently "close" nodes: if a better `g` shows up later,
re-push and re-expand; `best_g` guards correctness.

**Condensation**: `comps = strongly_connected_components(g)`, map
each node to its component index, add nodes `0..len(comps)-1`, then
for every original edge with `cu != cv` call `add_edge(cu, cv, 1.0)`
— dict storage deduplicates for you. No self-loops ever appear.
