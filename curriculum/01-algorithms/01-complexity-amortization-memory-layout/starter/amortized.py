"""Lesson 01-01: Dynamic array with amortized resizing, plus a ring buffer.

The constructors and read-only counters are already wired up. Your job is
to implement the operations marked TODO in ``starter/amortized.py``.
"""

from __future__ import annotations

from typing import Any, Iterator


class DynamicArray:
    """A list-like sequence backed by one contiguous, resizable array.

    Invariants:
    - The backing list has exactly ``_capacity`` slots; slots at or after
      ``_size`` are ``None`` padding.
    - ``0 <= _size <= _capacity`` and ``_capacity >= _initial_capacity``.
    - Growth doubles capacity; shrinking (with hysteresis) halves it only
      once the array is at most one-quarter full.
    """

    def __init__(self, initial_capacity: int = 4) -> None:
        if initial_capacity < 1:
            raise ValueError("initial_capacity must be >= 1")
        self._initial_capacity = initial_capacity
        self._capacity = initial_capacity
        self._data: list[Any] = [None] * self._capacity
        self._size = 0
        self._copies = 0
        self._resize_count = 0
        self._appends = 0

    @property
    def capacity(self) -> int:
        return self._capacity

    @property
    def copy_count(self) -> int:
        """Total elements copied by all resizes so far."""
        return self._copies

    @property
    def resize_count(self) -> int:
        return self._resize_count

    def __len__(self) -> int:
        return self._size

    def append(self, item: Any) -> None:
        """Append ``item``, growing (doubling) first if the array is full."""
        raise NotImplementedError("TODO: implement append")

    def amortized_cost(self) -> float:
        """Return ``(copy_count + appends) / max(1, appends)``."""
        raise NotImplementedError("TODO: implement amortized_cost")

    def __getitem__(self, index: int) -> Any:
        """Return the element at ``index`` (negative counts from the end)."""
        raise NotImplementedError("TODO: implement __getitem__")

    def __setitem__(self, index: int, value: Any) -> None:
        """Replace the element at ``index`` (negative counts from the end)."""
        raise NotImplementedError("TODO: implement __setitem__")

    def pop(self) -> Any:
        """Remove and return the last element, shrinking with hysteresis."""
        raise NotImplementedError("TODO: implement pop")

    def __iter__(self) -> Iterator[Any]:
        """Yield the live elements in order."""
        raise NotImplementedError("TODO: implement __iter__")


class RingBuffer:
    """Fixed-capacity circular buffer that overwrites the oldest item when full."""

    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self._capacity = capacity
        self._data: list[Any] = [None] * self._capacity
        self._head = 0  # slot holding the oldest live element
        self._size = 0

    @property
    def capacity(self) -> int:
        return self._capacity

    @property
    def is_full(self) -> bool:
        return self._size == self._capacity

    def __len__(self) -> int:
        return self._size

    def append(self, item: Any) -> None:
        """Add ``item`` as the newest element, overwriting the oldest if full."""
        raise NotImplementedError("TODO: implement append")

    def popleft(self) -> Any:
        """Remove and return the oldest element."""
        raise NotImplementedError("TODO: implement popleft")

    def __getitem__(self, index: int) -> Any:
        """Return element ``index`` where 0 is oldest, -1 is newest."""
        raise NotImplementedError("TODO: implement __getitem__")

    def __iter__(self) -> Iterator[Any]:
        """Yield elements from oldest to newest."""
        raise NotImplementedError("TODO: implement __iter__")
