"""Lesson 01-03: Indexed Min-Heap, Scheduler, SortedSet (starter)."""

from __future__ import annotations

from typing import Any, Iterator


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
        self._heap: list = []
        self._pos: dict[int, int] = {}
        self._next_handle = 0

    def __len__(self) -> int:
        return len(self._heap)

    def __contains__(self, handle: object) -> bool:
        raise NotImplementedError("TODO: implement __contains__")

    def push(self, priority: Any, item: Any) -> int:
        """Insert ``item``; return its handle (0, 1, 2, ... never reused)."""
        raise NotImplementedError("TODO: implement push")

    def pop(self) -> tuple[Any, Any]:
        """Remove and return the minimum ``(priority, item)``."""
        raise NotImplementedError("TODO: implement pop")

    def peek(self) -> tuple[Any, Any]:
        """Return the minimum ``(priority, item)`` without removing it."""
        raise NotImplementedError("TODO: implement peek")

    def update_priority(self, handle: int, new_priority: Any) -> None:
        """Change a live entry's priority (decrease or increase)."""
        raise NotImplementedError("TODO: implement update_priority")

    def remove(self, handle: int) -> tuple[Any, Any]:
        """Remove a live entry by handle; return its ``(priority, item)``."""
        raise NotImplementedError("TODO: implement remove")


class Scheduler:
    """Task scheduler backed by an :class:`IndexedMinHeap`."""

    def __init__(self) -> None:
        self._heap = IndexedMinHeap()
        self._tasks: dict[str, tuple[int, int, Any]] = {}

    def __len__(self) -> int:
        raise NotImplementedError("TODO: implement __len__")

    def __contains__(self, task_id: object) -> bool:
        raise NotImplementedError("TODO: implement __contains__")

    def schedule(self, task_id: str, run_at: int, payload: Any) -> None:
        raise NotImplementedError("TODO: implement schedule")

    def cancel(self, task_id: str) -> bool:
        raise NotImplementedError("TODO: implement cancel")

    def advance(self, now: int) -> list:
        """Remove and return payloads with ``run_at <= now`` in due order."""
        raise NotImplementedError("TODO: implement advance")

    def next_run_at(self) -> int | None:
        raise NotImplementedError("TODO: implement next_run_at")


class SortedSet:
    """Ordered set backed by a sorted list (bisect-based)."""

    def __init__(self, items: Any = None) -> None:
        self._items: list = []

    def __len__(self) -> int:
        return len(self._items)

    def __contains__(self, item: Any) -> bool:
        raise NotImplementedError("TODO: implement __contains__")

    def __iter__(self) -> Iterator[Any]:
        raise NotImplementedError("TODO: implement __iter__")

    def add(self, item: Any) -> None:
        raise NotImplementedError("TODO: implement add")

    def discard(self, item: Any) -> None:
        raise NotImplementedError("TODO: implement discard")

    def range(self, lo: Any, hi: Any) -> list:
        """Return sorted items ``x`` with ``lo <= x <= hi`` (both inclusive)."""
        raise NotImplementedError("TODO: implement range")

    def min(self) -> Any:
        raise NotImplementedError("TODO: implement min")

    def max(self) -> Any:
        raise NotImplementedError("TODO: implement max")
