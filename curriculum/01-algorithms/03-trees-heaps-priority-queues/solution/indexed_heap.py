"""Lesson 01-03 Reference Solution: Indexed Min-Heap, Scheduler, SortedSet."""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from typing import Any, Iterator


@dataclass
class _Entry:
    priority: Any
    seq: int
    handle: int
    item: Any


class IndexedMinHeap:
    """Binary min-heap on a flat list with a handle -> index map.

    Parent of ``i`` is ``(i - 1) // 2``; children are ``2*i + 1``
    and ``2*i + 2``. Ordering is by ``(priority, seq)`` where ``seq``
    is a monotonically increasing insertion sequence, so equal
    priorities pop FIFO and items themselves are never compared.
    Handles are monotonically increasing ints starting at 0 and are
    never reused, even after pop/remove.
    """

    def __init__(self) -> None:
        self._heap: list[_Entry] = []
        self._pos: dict[int, int] = {}
        self._next_handle = 0

    def __len__(self) -> int:
        return len(self._heap)

    def __contains__(self, handle: object) -> bool:
        return handle in self._pos

    # -- internal helpers -------------------------------------------------

    @staticmethod
    def _less(a: _Entry, b: _Entry) -> bool:
        if a.priority != b.priority:
            return a.priority < b.priority
        return a.seq < b.seq

    def _swap(self, i: int, j: int) -> None:
        heap = self._heap
        heap[i], heap[j] = heap[j], heap[i]
        self._pos[heap[i].handle] = i
        self._pos[heap[j].handle] = j

    def _sift_up(self, i: int) -> int:
        heap = self._heap
        while i > 0:
            parent = (i - 1) // 2
            if not self._less(heap[i], heap[parent]):
                break
            self._swap(i, parent)
            i = parent
        return i

    def _sift_down(self, i: int) -> int:
        heap = self._heap
        n = len(heap)
        while True:
            left = 2 * i + 1
            right = 2 * i + 2
            smallest = i
            if left < n and self._less(heap[left], heap[smallest]):
                smallest = left
            if right < n and self._less(heap[right], heap[smallest]):
                smallest = right
            if smallest == i:
                break
            self._swap(i, smallest)
            i = smallest
        return i

    def _fix(self, i: int) -> None:
        # Sift up first (handles a decreased priority), then sift down
        # from wherever the entry landed (handles an increased one).
        i = self._sift_up(i)
        self._sift_down(i)

    def _remove_at(self, i: int) -> _Entry:
        removed = self._heap[i]
        last = self._heap.pop()
        del self._pos[removed.handle]
        if i < len(self._heap):
            self._heap[i] = last
            self._pos[last.handle] = i
            self._fix(i)
        return removed

    # -- public API -------------------------------------------------------

    def push(self, priority: Any, item: Any) -> int:
        handle = self._next_handle
        self._next_handle += 1
        entry = _Entry(priority=priority, seq=handle, handle=handle, item=item)
        self._heap.append(entry)
        self._pos[handle] = len(self._heap) - 1
        self._sift_up(len(self._heap) - 1)
        return handle

    def pop(self) -> tuple[Any, Any]:
        if not self._heap:
            raise IndexError("pop from empty heap")
        entry = self._remove_at(0)
        return (entry.priority, entry.item)

    def peek(self) -> tuple[Any, Any]:
        if not self._heap:
            raise IndexError("peek from empty heap")
        entry = self._heap[0]
        return (entry.priority, entry.item)

    def update_priority(self, handle: int, new_priority: Any) -> None:
        idx = self._pos.get(handle)
        if idx is None:
            raise KeyError(handle)
        self._heap[idx].priority = new_priority
        self._fix(idx)

    def remove(self, handle: int) -> tuple[Any, Any]:
        idx = self._pos.get(handle)
        if idx is None:
            raise KeyError(handle)
        entry = self._remove_at(idx)
        return (entry.priority, entry.item)


class Scheduler:
    """Task scheduler backed by an :class:`IndexedMinHeap`."""

    def __init__(self) -> None:
        self._heap = IndexedMinHeap()
        # task_id -> (handle, run_at, payload)
        self._tasks: dict[str, tuple[int, int, Any]] = {}

    def __len__(self) -> int:
        return len(self._tasks)

    def __contains__(self, task_id: object) -> bool:
        return task_id in self._tasks

    def schedule(self, task_id: str, run_at: int, payload: Any) -> None:
        if task_id in self._tasks:
            raise ValueError(f"duplicate live task_id: {task_id!r}")
        handle = self._heap.push(run_at, task_id)
        self._tasks[task_id] = (handle, run_at, payload)

    def cancel(self, task_id: str) -> bool:
        entry = self._tasks.pop(task_id, None)
        if entry is None:
            return False
        handle = entry[0]
        self._heap.remove(handle)
        return True

    def advance(self, now: int) -> list:
        due: list = []
        while len(self._heap) > 0:
            run_at, task_id = self._heap.peek()
            if run_at > now:
                break
            self._heap.pop()
            _handle, _run_at, payload = self._tasks.pop(task_id)
            due.append(payload)
        return due

    def next_run_at(self) -> int | None:
        if len(self._heap) == 0:
            return None
        return self._heap.peek()[0]


class SortedSet:
    """Ordered set backed by a sorted list (bisect-based)."""

    def __init__(self, items: Any = None) -> None:
        self._items: list = []
        if items is not None:
            for item in items:
                self.add(item)

    def __len__(self) -> int:
        return len(self._items)

    def __contains__(self, item: Any) -> bool:
        idx = bisect.bisect_left(self._items, item)
        return idx < len(self._items) and self._items[idx] == item

    def __iter__(self) -> Iterator[Any]:
        return iter(list(self._items))

    def add(self, item: Any) -> None:
        idx = bisect.bisect_left(self._items, item)
        if idx < len(self._items) and self._items[idx] == item:
            return
        self._items.insert(idx, item)

    def discard(self, item: Any) -> None:
        idx = bisect.bisect_left(self._items, item)
        if idx < len(self._items) and self._items[idx] == item:
            del self._items[idx]

    def range(self, lo: Any, hi: Any) -> list:
        """Return sorted items ``x`` with ``lo <= x <= hi`` (both inclusive)."""
        left = bisect.bisect_left(self._items, lo)
        right = bisect.bisect_right(self._items, hi)
        return list(self._items[left:right])

    def min(self) -> Any:
        if not self._items:
            raise ValueError("empty")
        return self._items[0]

    def max(self) -> Any:
        if not self._items:
            raise ValueError("empty")
        return self._items[-1]
