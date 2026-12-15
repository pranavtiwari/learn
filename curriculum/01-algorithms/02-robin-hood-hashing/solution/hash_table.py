"""Lesson 01-02 Reference Solution: Robin Hood Hash Map."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterator


@dataclass
class _Entry:
    key: Any
    value: Any
    dist: int


class RobinHoodHashMap:
    """Hash table using Robin Hood linear probing and backward-shift deletion."""

    def __init__(self, initial_capacity: int = 8, max_load_factor: float = 0.7) -> None:
        if initial_capacity < 1:
            raise ValueError("initial_capacity must be >= 1")
        if not (0.1 <= max_load_factor < 1.0):
            raise ValueError("max_load_factor must be in [0.1, 1.0)")
        self._capacity = initial_capacity
        self._max_load_factor = max_load_factor
        self._size = 0
        self._buckets: list[_Entry | None] = [None] * self._capacity

    @property
    def capacity(self) -> int:
        return self._capacity

    def __len__(self) -> int:
        return self._size

    def __contains__(self, key: Any) -> bool:
        return self._find_slot(key) is not None

    def _find_slot(self, key: Any) -> int | None:
        idx = hash(key) % self._capacity
        dist = 0
        while True:
            entry = self._buckets[idx]
            if entry is None or dist > entry.dist:
                return None
            if entry.key == key:
                return idx
            idx = (idx + 1) % self._capacity
            dist += 1

    def _resize(self, new_capacity: int) -> None:
        old_buckets = self._buckets
        self._capacity = new_capacity
        self._buckets = [None] * new_capacity
        self._size = 0
        for entry in old_buckets:
            if entry is not None:
                self._insert_raw(entry.key, entry.value)

    def _insert_raw(self, key: Any, value: Any) -> None:
        idx = hash(key) % self._capacity
        cur = _Entry(key, value, 0)
        while True:
            existing = self._buckets[idx]
            if existing is None:
                self._buckets[idx] = cur
                self._size += 1
                return
            if existing.key == cur.key:
                existing.value = cur.value
                return
            if existing.dist < cur.dist:
                self._buckets[idx] = cur
                cur = existing
            idx = (idx + 1) % self._capacity
            cur.dist += 1

    def put(self, key: Any, value: Any) -> None:
        if (self._size + 1) / self._capacity > self._max_load_factor:
            self._resize(self._capacity * 2)
        self._insert_raw(key, value)

    def get(self, key: Any, default: Any = None) -> Any:
        slot = self._find_slot(key)
        if slot is None:
            return default
        entry = self._buckets[slot]
        assert entry is not None
        return entry.value

    def delete(self, key: Any) -> bool:
        idx = self._find_slot(key)
        if idx is None:
            return False

        self._size -= 1
        while True:
            next_idx = (idx + 1) % self._capacity
            next_entry = self._buckets[next_idx]
            if next_entry is None or next_entry.dist == 0:
                self._buckets[idx] = None
                return True
            next_entry.dist -= 1
            self._buckets[idx] = next_entry
            idx = next_idx

    def keys(self) -> Iterator[Any]:
        for entry in self._buckets:
            if entry is not None:
                yield entry.key
