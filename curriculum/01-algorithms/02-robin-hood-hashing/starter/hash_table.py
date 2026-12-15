"""Lesson 01-02: Open-Addressing Hash Map with Robin Hood Hashing."""

from __future__ import annotations

from typing import Any, Iterator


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
        self._buckets: list[Any] = [None] * self._capacity

    @property
    def capacity(self) -> int:
        return self._capacity

    def __len__(self) -> int:
        return self._size

    def __contains__(self, key: Any) -> bool:
        raise NotImplementedError("TODO: implement __contains__")

    def put(self, key: Any, value: Any) -> None:
        """Insert or update `key` with `value` using Robin Hood probing."""
        raise NotImplementedError("TODO: implement put")

    def get(self, key: Any, default: Any = None) -> Any:
        """Return value for `key`, or `default` if not present."""
        raise NotImplementedError("TODO: implement get")

    def delete(self, key: Any) -> bool:
        """Remove `key` using backward-shift deletion. Return True if removed."""
        raise NotImplementedError("TODO: implement delete")

    def keys(self) -> Iterator[Any]:
        """Yield all keys currently stored in the map."""
        raise NotImplementedError("TODO: implement keys")
