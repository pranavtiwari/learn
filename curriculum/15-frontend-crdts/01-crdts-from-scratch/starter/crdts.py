"""State-based CRDT implementations (GCounter, PNCounter, LWWElementSet, ORSet)."""

from __future__ import annotations

from typing import Hashable


class GCounter:
    """Grow-only state-based CRDT counter."""

    def __init__(self, node_id: str, counts: dict[str, int] | None = None) -> None:
        self.node_id = node_id
        self._counts: dict[str, int] = dict(counts) if counts is not None else {}

    def increment(self, amount: int = 1) -> None:
        raise NotImplementedError("TODO: implement GCounter.increment")

    def value(self) -> int:
        raise NotImplementedError("TODO: implement GCounter.value")

    def state(self) -> dict[str, int]:
        raise NotImplementedError("TODO: implement GCounter.state")

    def merge(self, other: GCounter) -> None:
        raise NotImplementedError("TODO: implement GCounter.merge")

    def merged(self, other: GCounter) -> GCounter:
        raise NotImplementedError("TODO: implement GCounter.merged")

    def delta_since(self, peer_state: dict[str, int]) -> GCounter:
        raise NotImplementedError("TODO: implement GCounter.delta_since")

    def copy(self, node_id: str | None = None) -> GCounter:
        raise NotImplementedError("TODO: implement GCounter.copy")


class PNCounter:
    """Positive-Negative counter built from two GCounters."""

    def __init__(self, node_id: str) -> None:
        self.node_id = node_id
        self._p = GCounter(node_id)
        self._n = GCounter(node_id)

    def increment(self, amount: int = 1) -> None:
        raise NotImplementedError("TODO: implement PNCounter.increment")

    def decrement(self, amount: int = 1) -> None:
        raise NotImplementedError("TODO: implement PNCounter.decrement")

    def value(self) -> int:
        raise NotImplementedError("TODO: implement PNCounter.value")

    def merge(self, other: PNCounter) -> None:
        raise NotImplementedError("TODO: implement PNCounter.merge")

    def merged(self, other: PNCounter) -> PNCounter:
        raise NotImplementedError("TODO: implement PNCounter.merged")

    def copy(self, node_id: str | None = None) -> PNCounter:
        raise NotImplementedError("TODO: implement PNCounter.copy")


class LWWElementSet:
    """Last-Writer-Wins Element Set with configurable tie-breaking bias ('add' or 'remove')."""

    def __init__(self, bias: str = "add") -> None:
        if bias not in ("add", "remove"):
            raise ValueError(f"invalid bias: {bias!r}")
        self.bias = bias
        self._add_set: dict[Hashable, float | int] = {}
        self._remove_set: dict[Hashable, float | int] = {}

    def add(self, element: Hashable, timestamp: float | int) -> None:
        raise NotImplementedError("TODO: implement LWWElementSet.add")

    def remove(self, element: Hashable, timestamp: float | int) -> None:
        raise NotImplementedError("TODO: implement LWWElementSet.remove")

    def contains(self, element: Hashable) -> bool:
        raise NotImplementedError("TODO: implement LWWElementSet.contains")

    def elements(self) -> set[Hashable]:
        raise NotImplementedError("TODO: implement LWWElementSet.elements")

    def merge(self, other: LWWElementSet) -> None:
        raise NotImplementedError("TODO: implement LWWElementSet.merge")

    def merged(self, other: LWWElementSet) -> LWWElementSet:
        raise NotImplementedError("TODO: implement LWWElementSet.merged")

    def copy(self) -> LWWElementSet:
        raise NotImplementedError("TODO: implement LWWElementSet.copy")


class ORSet:
    """Observed-Remove Set with unique per-add tags and add-wins concurrency semantics."""

    def __init__(self, node_id: str) -> None:
        self.node_id = node_id
        self._seq = 0
        self._adds: dict[Hashable, set[tuple[str, int]]] = {}
        self._tombstones: set[tuple[str, int]] = set()

    def add(self, element: Hashable) -> tuple[str, int]:
        raise NotImplementedError("TODO: implement ORSet.add")

    def remove(self, element: Hashable) -> None:
        raise NotImplementedError("TODO: implement ORSet.remove")

    def contains(self, element: Hashable) -> bool:
        raise NotImplementedError("TODO: implement ORSet.contains")

    def elements(self) -> set[Hashable]:
        raise NotImplementedError("TODO: implement ORSet.elements")

    def merge(self, other: ORSet) -> None:
        raise NotImplementedError("TODO: implement ORSet.merge")

    def merged(self, other: ORSet) -> ORSet:
        raise NotImplementedError("TODO: implement ORSet.merged")

    def known_tags(self) -> tuple[set[tuple[str, int]], set[tuple[str, int]]]:
        raise NotImplementedError("TODO: implement ORSet.known_tags")

    def delta_since(
        self,
        peer_known_tags: set[tuple[str, int]],
        peer_tombstones: set[tuple[str, int]],
    ) -> ORSet:
        raise NotImplementedError("TODO: implement ORSet.delta_since")

    def copy(self, node_id: str | None = None) -> ORSet:
        raise NotImplementedError("TODO: implement ORSet.copy")
