# Hints for 01-03: Trees, Heaps & Priority Queues

## Level 1 — Entry Representation & Index Arithmetic

Store each heap entry as a small mutable object (e.g. a list
`[priority, seq, handle, item]` or a `@dataclass`) in one flat list.
The whole tree is implicit in the indices:

```python
parent = (i - 1) // 2
left   = 2 * i + 1
right  = 2 * i + 2
```

Order entries by the pair `(priority, seq)` — never compare `item`.
`seq` is a monotonically increasing insertion counter, so equal
priorities pop FIFO. Since handles are also monotonic and never
reused, the handle itself can serve as `seq`.

For the indexed heap, maintain `self._pos: dict[handle, index]` and
update it inside your single `_swap(i, j)` helper — every swap fixes
both entries' positions, so the map can never drift out of sync.

## Level 2 — Sift Up, Sift Down, and Fixing Arbitrary Positions

```python
def _sift_up(self, i):
    while i > 0:
        p = (i - 1) // 2
        if not less(self._heap[i], self._heap[p]):
            break
        self._swap(i, p)
        i = p
    return i

def _sift_down(self, i):
    n = len(self._heap)
    while True:
        left, right = 2 * i + 1, 2 * i + 2
        smallest = i
        if left < n and less(self._heap[left], self._heap[smallest]):
            smallest = left
        if right < n and less(self._heap[right], self._heap[smallest]):
            smallest = right
        if smallest == i:
            break
        self._swap(i, smallest)
        i = smallest
    return i
```

- `push`: append, record the position, then `_sift_up`.
- `pop`: save the root, move the last entry to index 0, `_sift_down(0)`.
- `_fix(i)` for update/remove: `_sift_down(_sift_up(i))` — after an
  increase the sift-up is a no-op and sift-down does the work; after a
  decrease the entry bubbles up and sift-down at the new spot is a no-op.
- `remove_at(i)`: pop the last entry off the end; if `i` is not the last
  slot, drop that entry into slot `i`, update its recorded position, and
  `_fix(i)`. Delete the removed handle from `_pos` first so it goes stale.

For `SortedSet`, use `bisect.bisect_left` for search/insert and
`bisect.bisect_right(..., hi)` so `range(lo, hi)` includes both ends.

## Level 3 — Scheduler Glue & Stale-Handle Discipline

`Scheduler` keeps `task_id -> (handle, run_at, payload)` next to the
heap, which stores `run_at` as the priority and `task_id` as the item:

```python
def schedule(self, task_id, run_at, payload):
    if task_id in self._tasks:
        raise ValueError(...)
    handle = self._heap.push(run_at, task_id)
    self._tasks[task_id] = (handle, run_at, payload)

def cancel(self, task_id):
    entry = self._tasks.pop(task_id, None)
    if entry is None:
        return False
    self._heap.remove(entry[0])
    return True

def advance(self, now):
    due = []
    while len(self._heap) and self._heap.peek()[0] <= now:
        _run_at, task_id = self._heap.pop()
        due.append(self._tasks.pop(task_id)[2])
    return due
```

Because heap ties break by insertion sequence, tasks sharing a
`run_at` fire in schedule order automatically.

Stale handles: never reuse a handle number, and delete it from `_pos`
on pop/remove. Then `update_priority`/`remove` are just
`idx = self._pos.get(handle)` + `raise KeyError(handle)` if `None` —
no special "dead" flag needed, and a stale handle can never alias a
live entry.
