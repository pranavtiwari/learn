# Lesson 01-04: Graphs, Shortest Paths & Dependency Resolution

**Track:** `01-algorithms` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min
**Prerequisites:** 01-02, 01-03

---

## 1. Why This Matters

Almost every nontrivial system is secretly a graph problem:

- **Build systems** (Make, Bazel) are dependency DAGs — a topological order *is* the build order, and a cycle means "this can never build."
- **Package managers** resolve installation order the same way, and must produce a readable *cycle witness* when resolution fails.
- **Routers and maps** need shortest paths over weighted graphs: Dijkstra (used here) and A\* (used in game pathfinding and navigation) are the same "expand the most promising node" idea with different priorities.

This lesson gives you the three graph tools senior engineers reach for reflexively: **topological sort with cycle diagnostics**, **strongly connected components + condensation** (collapsing mutually-dependent blobs into a DAG), and **Dijkstra/A\* shortest paths** — all with deterministic output, because flaky ordering in build logs and route results is a real production pain.

---

## 2. Core Mental Model

### 2.1 Representation: adjacency dict, sorted iteration

`DiGraph` stores `node -> {neighbour: weight}`. Edge weights may be any float in storage; Dijkstra & A\* reject negatives themselves (their invariant breaks otherwise). Nodes are hashable and mutually comparable within a graph (`str`, `int`, or `(x, y)` tuples all work). **Every traversal iterates nodes and neighbours in sorted order** — that single habit is what makes every algorithm below deterministic and testable.

```text
Adjacency view                SCCs of the same graph        Condensation (DAG)

a -> b (2)                    {a, b, c}  a<->b<->c cycle     comp 0 --> comp 1
a -> c (1)          ==>       {d}        sink                (node i = SCC i)
c -> b (5)                    {e}        isolated? no:
b -> d (1)                    e -> c                              comp 2
```
Concrete example: edges `a->b, b->c, c->a, c->d, e->c`. SCCs are `{a,b,c}`, `{d}`, `{e}`; the condensation has nodes `0,1,2` (in SCC-output order) with edges `0->1` and `2->0` — and, by construction, no cycles.

### 2.2 Topological order & Kahn's algorithm

A **topological order** lists every node after all its predecessors (`u->v` ⇒ `u` before `v`); it exists iff the graph is a DAG. **Kahn's algorithm** repeatedly emits a node whose in-degree (within the not-yet-emitted graph) is zero, decrementing successors' in-degrees. If the process stalls with nodes left, those nodes lie on/behind a cycle.

Here ties break deterministically: among all ready (in-degree-0) nodes, always emit the **smallest** first (a heap keyed by sorted-node rank). So the output is one canonical order, not "some valid order."

### 2.3 Finding a cycle witness: DFS colours

For a useful error message, "there is a cycle" isn't enough — you need *which* cycle. Colour DFS nodes **white** (unvisited), **grey** (on the current recursion stack), **black** (finished). An edge to a **grey** node is a back edge closing a cycle; the grey stack slice from that node is the witness, returned **without repeating the start**: `["a", "b", "c"]` means `a->b->c->a`. A self-loop yields `["v"]`. `topological_sort` raises `CycleError` carrying exactly this witness in its `.cycle` attribute.

### 2.4 Tarjan's SCCs and lowlink intuition

A **strongly connected component** is a maximal set where every node reaches every other. Tarjan's algorithm runs one DFS, numbering nodes by discovery `index`. Each node tracks `lowlink[v]` = the smallest index reachable from `v` by tree edges plus at most one back edge. When `lowlink[v] == index[v]`, `v` is the root of an SCC: pop the stack down to `v` and that's one component. Output is canonicalised: each component sorted, components sorted by first element.

**Condensation** contracts each SCC to a single node (id = its index in that canonical output), drops self-loops, deduplicates parallel edges, weight 1.0. The result is always a DAG — so "find the dependency cycles, collapse them, then topologically order the rest" is a standard build-system move.

### 2.5 Dijkstra's invariant

Maintain tentative distances `dist`. Repeatedly **settle** the unsettled node with smallest `dist` via a min-heap: with non-negative weights, any alternative route to that node would have to leave the settled set through an edge costing ≥ 0 more, so its distance is final. Relax its outgoing edges (`dist[v] = min(dist[v], dist[u] + w)`), recording `prev[v] = u` on improvement. `dist` covers **all** nodes (`inf` if unreachable); `prev` covers only reached nodes, with `prev[source] = None`.

Negative weights break the invariant (a settled node might be improvable later), so Dijkstra/A\* raise `ValueError` if *any* edge in the graph is negative — even on unreachable components.

### 2.6 A\*: Dijkstra guided by an admissible heuristic

A\* orders the heap by `f = g + h(node)`, where `g` is the true cost so far and `h` estimates the remaining cost to the target. If `h` is **admissible** (never overestimates the true remaining cost), the first time the target is popped its `g` is optimal — same guarantee as Dijkstra, usually with far fewer expansions. An inadmissible heuristic can return a suboptimal path; that's a caller bug, not an algorithm bug. Ties in `f` break by insertion counter (discovery order), keeping results deterministic.

### Edge cases (the contract)

- Empty graph: topo `[]`, SCCs `[]`, `find_cycle` `None`, condensation empty.
- Missing source/target in shortest-path calls → `ValueError` (validated *before* the `source == target` shortcut, which returns `(0.0, [source])` for a present node).
- Unreachable target → `(inf, [])`. Unreachable nodes appear in `dist` with `inf` but *not* in `prev`.
- `neighbors(u)`/`out_edges(u)` on an absent node → `KeyError`. Duplicate `add_edge` overwrites the weight.

### Complexity summary

| Algorithm | Time | Space | Notes |
|---|---|---|---|
| `find_cycle` (DFS colours) | `O(V + E)` | `O(V)` | returns a witness cycle |
| `topological_sort` (Kahn) | `O(V + E)` | `O(V)` | smallest-ready-first |
| Tarjan SCC | `O(V + E)` | `O(V)` | lowlink + stack |
| `condensation` | `O(V + E)` | `O(V + E)` | always a DAG |
| Dijkstra (binary heap) | `O((V + E) log V)` | `O(V)` | non-negative weights required |
| A\* | `O((V + E) log V)` worst case | `O(V)` | optimal iff heuristic admissible |

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 01-04
```

Open `work/01-04/graphs.py`. `DiGraph` storage (below) already works in the starter; implement the algorithm functions. Stdlib only, Python 3.9+.

1. **`CycleError(ValueError)`** — attribute `.cycle: list` (see §2.3; default `[]`). Constructor accepts `CycleError(message, cycle=...)` or `CycleError(cycle=[...])`.
2. **`DiGraph`** (provided in starter)
   - `add_node(n)`, `add_edge(u, v, weight=1.0)` (auto-adds endpoints; any weight allowed in storage).
   - `nodes()` sorted; `neighbors(u) -> [(v, weight)]` sorted by `v`; `out_edges(u)` same, or `out_edges()` → all `[(u, v, weight)]` sorted.
   - `__contains__`, `__len__` = node count.
3. **`find_cycle(g) -> list | None`** — witness without repeated start, or `None` for a DAG. Deterministic (sorted iteration).
4. **`topological_sort(g) -> list`** — Kahn, smallest ready node first; raises `CycleError(cycle=find_cycle(g) or [])` if cyclic.
5. **`strongly_connected_components(g) -> list[list]`** — Tarjan (recursive is fine); each component sorted, components sorted by first element.
6. **`condensation(g) -> DiGraph`** — node `i` = SCC `i` (ints); deduplicated 1.0 edges between distinct components; no self-loops.
7. **`dijkstra(g, source) -> (dist, prev)`** — `ValueError` if source missing or any weight negative; `dist` covers all nodes (`inf` unreachable), `prev` only reached nodes (`prev[source] = None`).
8. **`shortest_path(g, source, target) -> (float, list)`** — `(inf, [])` unreachable; `(0.0, [source])` when `source == target` (after validation); missing source/target or negative weights → `ValueError`.
9. **`astar(g, source, target, heuristic) -> (float, list)`** — same returns/validation as (8); `heuristic(node) -> float` assumed admissible; tie-break deterministically with an insertion counter.

Run the test suite:

```bash
./learn test 01-04
```

---

## 4. Further Reading

- Thomas H. Cormen et al., *Introduction to Algorithms* (CLRS), Chapters 22–24 — DFS/topological sort & SCCs (Ch. 22), single-source shortest paths, Dijkstra and Bellman-Ford (Ch. 24).
- Robert Tarjan, "Depth-first search and linear graph algorithms" (1972) — the original lowlink SCC paper.
- Edsger W. Dijkstra, "A note on two problems in connexion with graphs" (1959) — the original shortest-path note.
- Peter Hart, Nils Nilsson & Bertram Raphael, "A Formal Basis for the Heuristic Determination of Minimum Cost Paths" (1968) — the A\* paper; admissibility defined precisely.
- Robert Sedgewick & Kevin Wayne, *Algorithms* (4th ed.), §4.1–4.4 — directed graphs, topological sort, SCCs, and shortest paths done visually.
