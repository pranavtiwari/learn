"""Lesson 01-01 Reference Solution: Dynamic array and ring buffer.

Design notes
------------
* Growth doubles capacity, so the total copying done by all resizes up to
  ``n`` appends is ``capacity/2 + capacity/4 + ... < 2n`` -- an amortized
  O(1) copies per append (see README for the potential-function proof).
* Shrinking uses hysteresis: capacity only halves when the array drops to
  one-quarter full, never merely at half full. After a shrink the array is
  at most half full, so an alternating append/pop sequence cannot thrash
  between grow and shrink.
"""

from __future__ import annotations

from typing import Any, Iterator


class DynamicArray:
    """A list-like sequence backed by one contiguous, resizable array."""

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

    def _resize(self, new_capacity: int) -> None:
        new_data: list[Any] = [None] * new_capacity
        for i in range(self._size):
            new_data[i] = self._data[i]
        self._copies += self._size
        self._resize_count += 1
        self._data = new_data
        self._capacity = new_capacity

    def _normalize_index(self, index: int) -> int:
        if index < 0:
            index += self._size
        if not 0 <= index < self._size:
            raise IndexError("DynamicArray index out of range")
        return index

    def append(self, item: Any) -> None:
        if self._size == self._capacity:
            self._resize(max(1, 2 * self._capacity))
        self._data[self._size] = item
        self._size += 1
        self._appends += 1

    def amortized_cost(self) -> float:
        return (self._copies + self._appends) / max(1, self._appends)

    def __getitem__(self, index: int) -> Any:
        return self._data[self._normalize_index(index)]

    def __setitem__(self, index: int, value: Any) -> None:
        self._data[self._normalize_index(index)] = value

    def pop(self) -> Any:
        if self._size == 0:
            raise IndexError("pop from empty DynamicArray")
        self._size -= 1
        item = self._data[self._size]
        self._data[self._size] = None
        if (
            self._size <= self._capacity // 4
            and self._capacity // 2 >= self._initial_capacity
            and self._capacity > self._initial_capacity
        ):
            self._resize(max(self._initial_capacity, self._capacity // 2))
        return item

    def __iter__(self) -> Iterator[Any]:
        for i in range(self._size):
            yield self._data[i]


class RingBuffer:
    """Fixed-capacity circular buffer that overwrites the oldest item when full.

    ``_head`` points at the oldest live element; the newest element lives
    at ``(_head + _size - 1) % _capacity``. All operations are O(1) worst
    case -- there is no resizing and no element ever moves.
    """

    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self._capacity = capacity
        self._data: list[Any] = [None] * self._capacity
        self._head = 0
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
        if self._size == self._capacity:
            # Overwrite the oldest element and advance the head past it.
            self._data[self._head] = item
            self._head = (self._head + 1) % self._capacity
        else:
            self._data[(self._head + self._size) % self._capacity] = item
            self._size += 1

    def popleft(self) -> Any:
        if self._size == 0:
            raise IndexError("popleft from empty RingBuffer")
        item = self._data[self._head]
        self._data[self._head] = None
        self._head = (self._head + 1) % self._capacity
        self._size -= 1
        return item

    def _normalize_index(self, index: int) -> int:
        if index < 0:
            index += self._size
        if not 0 <= index < self._size:
            raise IndexError("RingBuffer index out of range")
        return index

    def __getitem__(self, index: int) -> Any:
        slot = (self._head + self._normalize_index(index)) % self._capacity
        return self._data[slot]

    def __iter__(self) -> Iterator[Any]:
        for i in range(self._size):
            yield self._data[(self._head + i) % self._capacity]
