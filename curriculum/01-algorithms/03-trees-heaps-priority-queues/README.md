# Lesson 01-03: Trees, Heaps & Priority Queues

**Track:** `01-algorithms` | **Difficulty:** L1 (Foundations) | **Language:** Python | **Est. Time:** 60 min
**Prerequisite:** 01-01

---

## 1. Why This Matters

A **priority queue** answers one question fast: *"what is the smallest (or largest) thing?"*
Operating systems use it to pick the next task to run, network routers use it to send the
most urgent packet first, Dijkstra's shortest-path algorithm uses it to always expand the
closest unvisited vertex, and build systems use it to run jobs in dependency order.

The data structure behind it — the **binary heap** — is a *complete binary tree* stored in a
flat array. That one design choice gives you `O(log n)` insert/extract with excellent cache
behaviour, no pointers, and no balancing bookkeeping. This lesson builds the heap by hand,
then extends it with a **handle map** so callers can find, update, and delete any entry in
`O(log n)` — the operation (often called *decrease-key*) that plain heaps cannot do.

---

## 2. Core Mental Model

### 2.1 A heap is a tree flattened into an array

A binary **min-heap** is a complete binary tree where every parent is `<=` its children.
"Complete" means every level is full except possibly the last, filled left to right — so the
tree needs no pointers at all. Index arithmetic on a 0-based list does everything:

```text
index:     0       1       2       3       4       5       6
value:   [ 1  |    3   |    2   |    7   |    4   |    8   |    5   ]
            └──────┬──────┘        parent(i) = (i - 1) // 2
        children(i) = 2*i + 1  and  2*i + 2
```

- `parent(i) = (i - 1) // 2`
- `left_child(i) = 2*i + 1`, `right_child(i) = 2*i + 2`
- The minimum is always at index `0`. The heap invariant only constrains
  parent-vs-child — siblings are unordered, and the array is *not* sorted.

**Sift-up** (on insert): append at the end, then swap with the parent while the new entry
is smaller. **Sift-down** (on extract): move the last element to the root, then swap it
with its smaller child while a child is smaller. Both walk one root-to-leaf path, so both
cost `O(log n)`.

### 2.2 Why an array beats a pointer tree (cache)

A balanced binary search tree made of heap-allocated nodes scatters entries across memory:
following a pointer is often a **cache miss** (~100 ns) because the next node lives on a
different cache line. A flat heap array keeps a parent and its children within a few dozen
bytes of each other, and sift operations walk *contiguous, predictable* memory. Fewer
cache misses, no pointer chasing, no per-node allocation — which is why production heaps
(in language standard libraries, event loops, and game engines) are arrays, not trees of
objects. The same theme as Lesson 01-02: contiguous beats clever.

A **d-ary heap** generalises this: each node has up to `d` children
(`parent(i) = (i - 1) // d`, children `d*i + 1 … d*i + d`). Larger `d` makes the tree
shallower (fewer sift-up steps) at the cost of scanning more children per sift-down level.
The binary heap (`d = 2`) you build here is the reference point that trade-off is measured
against.

### 2.3 Ties: never compare payloads, break ties by insertion order

Real items (tasks, packets, payloads) usually have no ordering. So heap entries must be
ordered by `(priority, seq)` where `seq` is a monotonically increasing insertion counter:
equal priorities pop **FIFO by insertion sequence**, and items are never compared. This
also makes the heap *stable*, which schedulers and simulators rely on.

### 2.4 Indexed heap: handles + a position map = decrease-key

A plain heap can only touch the root. But Dijkstra's algorithm needs to say *"vertex `v`
just got a shorter distance — move it up"*, and a scheduler needs *"cancel this arbitrary
task"*. The fix is an **index map**: `push` returns an opaque **handle** (a monotonically
increasing int, never reused), and a dict `handle -> current index in the array` is updated
on every swap. Then:

- `update_priority(handle, p)`: look up the index, change the priority, sift up if it
  decreased or sift down if it increased — both directions must work.
- `remove(handle)`: look up the index, move the last element into the slot, sift to
  restore the invariant, and delete the handle.

Once a handle is popped or removed it is **stale**: passing it to `update_priority` or
`remove` raises `KeyError`, and `handle in heap` is `False`. Because handles are never
reused, a stale handle can never accidentally alias a new entry.

### 2.5 Application: a scheduler on top of the indexed heap

A timer/event scheduler is an indexed priority queue keyed by `run_at`:

- `schedule(task_id, run_at, payload)` — rejects a duplicate *live* `task_id`.
- `cancel(task_id)` — removes by handle; returns `False` if absent.
- `advance(now)` — repeatedly pops the minimum while `run_at <= now`, returning payloads
  in `(run_at, schedule order)` — the FIFO tie-break from §2.3 gives schedule order for free.
- `next_run_at()` — peek at the minimum, or `None` when empty.

Event loops, retry backoff timers, and TTL expiry all reduce to exactly this shape.

### 2.6 Ordered set: when you need *range* queries, not just the minimum

A heap deliberately throws away order — you cannot ask it for "everything between `lo`
and `hi`". For range queries over a sorted collection, a plain **sorted list** with
`bisect` is the honest baseline: `add`/`discard` are `O(n)` (list insertion shifts
elements, but in fast contiguous `memmove`), while `__contains__`, `min`, `max`, and
`range` are `O(log n + k)`. Production systems replace the list with a balanced tree
(B-tree, red-black tree) to make insertion `O(log n)` too — but the *interface*
(`range(lo, hi)` inclusive of both ends, sorted iteration) is identical, and for small
sets the list wins on simplicity and cache. You implement that interface here.

(In production Python, `heapq` is the stdlib binary heap — but it has no handles, no
decrease-key, and no arbitrary removal, which is precisely why this lesson builds the
indexed variant by hand.)

### Complexity summary

| Operation | IndexedMinHeap | Scheduler | SortedSet (list + bisect) |
|---|---|---|---|
| insert / add | `O(log n)` | `O(log n)` | `O(n)` insert, `O(log n)` search |
| extract min / due | `O(log n)` pop | `O(k log n)` for `k` due | — |
| peek / min / max | `O(1)` | `O(1)` `next_run_at` | `O(1)` |
| update / remove arbitrary | `O(log n)` by handle | `O(log n)` cancel | `O(n)` discard |
| contains | `O(1)` handle map | `O(1)` id map | `O(log n)` bisect |
| range query | — (heap is unordered) | — | `O(log n + k)` |

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 01-03
```

Open `work/01-03/indexed_heap.py` and implement three classes on a flat list
(`parent = (i - 1) // 2`, children `2*i + 1`, `2*i + 2`; do not delegate the core heap
to `heapq`):

1. **`IndexedMinHeap`**
   - `push(priority, item) -> int` — handles are monotonically increasing ints starting
     at `0`, never reused; equal priorities pop FIFO by insertion sequence.
   - `pop() -> (priority, item)` and `peek() -> (priority, item)` — both raise
     `IndexError` if empty; `peek` does not mutate.
   - `update_priority(handle, new_priority)` — `KeyError` if unknown/stale; must work
     for both decreases (sift up) and increases (sift down).
   - `remove(handle) -> (priority, item)` — `KeyError` if unknown/stale.
   - `__len__`, `__contains__(handle)`.
   - Priorities are `int`/`float`; items are arbitrary objects and must **never** be compared.
2. **`Scheduler`** (backed by `IndexedMinHeap`)
   - `schedule(task_id: str, run_at: int, payload)` — `ValueError` on duplicate live `task_id`.
   - `cancel(task_id) -> bool` — `False` if absent.
   - `advance(now: int) -> list` — remove and return payloads with `run_at <= now`,
     ordered by `(run_at, schedule order)`; future tasks stay queued.
   - `next_run_at() -> int | None`, `__len__`, `__contains__(task_id)`.
3. **`SortedSet`** (sorted list + `bisect`)
   - `add(item)`, `discard(item)` (no error if absent, like `set.discard`),
     `__contains__`, `__len__`, `__iter__` in sorted order.
   - `range(lo, hi) -> list` — **inclusive of both ends**: `lo <= x <= hi`.
   - `min()` / `max()` — raise `ValueError("empty")` when empty.

Run the test suite (including a seeded 500-operation randomized model test against a
sorted-list oracle):

```bash
./learn test 01-03
```

---

## 4. Further Reading

- Thomas H. Cormen et al., *Introduction to Algorithms* (CLRS), Chapter 6 — heapsorts and priority queues (binary heap foundations, decrease-key, Fibonacci heap motivation for Dijkstra).
- E. W. Dijkstra, "A note on two problems in connexion with graphs" (1959) — the original shortest-path paper whose inner loop is an indexed priority queue with decrease-key.
- Robert Sedgewick & Kevin Wayne, *Algorithms* (4th ed.), §2.4 "Priority Queues" — binary heap index arithmetic, sift up/down, and the indexed PQ used for Dijkstra done visually.
- CPython source, `Modules/_heapqmodule.c` and `Lib/heapq.py` — how a production stdlib binary heap is laid out over a plain list (compare against your manual implementation).
- *Go heap.Interface* and Rust `std::collections::BinaryHeap` docs — how other ecosystems expose (or deliberately omit) indexed/decrease-key operations.
