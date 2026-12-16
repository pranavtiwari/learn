"""State-based CRDT implementations (GCounter, PNCounter, LWWElementSet, ORSet)."""

from __future__ import annotations

from typing import Hashable


class GCounter:
    """Grow-only state-based CRDT counter."""

    def __init__(self, node_id: str, counts: dict[str, int] | None = None) -> None:
        self.node_id = node_id
        self._counts: dict[str, int] = dict(counts) if counts is not None else {}

    def increment(self, amount: int = 1) -> None:
        if amount < 0:
            raise ValueError("GCounter increment must be non-negative")
        self._counts[self.node_id] = self._counts.get(self.node_id, 0) + amount

    def value(self) -> int:
        return sum(self._counts.values())

    def state(self) -> dict[str, int]:
        return {k: v for k, v in self._counts.items() if v > 0}

    def merge(self, other: GCounter) -> None:
        for k, v in other._counts.items():
            if v > self._counts.get(k, 0):
                self._counts[k] = v

    def merged(self, other: GCounter) -> GCounter:
        out = self.copy()
        out.merge(other)
        return out

    def delta_since(self, peer_state: dict[str, int]) -> GCounter:
        delta_counts = {
            k: v
            for k, v in self._counts.items()
            if v > peer_state.get(k, 0)
        }
        return GCounter(self.node_id, counts=delta_counts)

    def copy(self, node_id: str | None = None) -> GCounter:
        target = self.node_id if node_id is None else node_id
        return GCounter(target, counts=dict(self._counts))


class PNCounter:
    """Positive-Negative counter built from two GCounters."""

    def __init__(self, node_id: str) -> None:
        self.node_id = node_id
        self._p = GCounter(node_id)
        self._n = GCounter(node_id)

    def increment(self, amount: int = 1) -> None:
        self._p.increment(amount)

    def decrement(self, amount: int = 1) -> None:
        self._n.increment(amount)

    def value(self) -> int:
        return self._p.value() - self._n.value()

    def merge(self, other: PNCounter) -> None:
        self._p.merge(other._p)
        self._n.merge(other._n)

    def merged(self, other: PNCounter) -> PNCounter:
        out = self.copy()
        out.merge(other)
        return out

    def copy(self, node_id: str | None = None) -> PNCounter:
        target = self.node_id if node_id is None else node_id
        out = PNCounter(target)
        out._p = self._p.copy(target)
        out._n = self._n.copy(target)
        return out


class LWWElementSet:
    """Last-Writer-Wins Element Set with configurable tie-breaking bias ('add' or 'remove')."""

    def __init__(self, bias: str = "add") -> None:
        if bias not in ("add", "remove"):
            raise ValueError(f"invalid bias: {bias!r}")
        self.bias = bias
        self._add_set: dict[Hashable, float | int] = {}
        self._remove_set: dict[Hashable, float | int] = {}

    def add(self, element: Hashable, timestamp: float | int) -> None:
        prev = self._add_set.get(element)
        if prev is None or timestamp > prev:
            self._add_set[element] = timestamp

    def remove(self, element: Hashable, timestamp: float | int) -> None:
        prev = self._remove_set.get(element)
        if prev is None or timestamp > prev:
            self._remove_set[element] = timestamp

    def contains(self, element: Hashable) -> bool:
        if element not in self._add_set:
            return False
        if element not in self._remove_set:
            return True
        add_ts = self._add_set[element]
        rem_ts = self._remove_set[element]
        if add_ts != rem_ts:
            return add_ts > rem_ts
        return self.bias == "add"

    def elements(self) -> set[Hashable]:
        return {e for e in self._add_set if self.contains(e)}

    def merge(self, other: LWWElementSet) -> None:
        if self.bias != other.bias:
            raise ValueError("cannot merge LWWElementSets with different tie-break biases")
        for k, ts in other._add_set.items():
            self.add(k, ts)
        for k, ts in other._remove_set.items():
            self.remove(k, ts)

    def merged(self, other: LWWElementSet) -> LWWElementSet:
        out = self.copy()
        out.merge(other)
        return out

    def copy(self) -> LWWElementSet:
        out = LWWElementSet(bias=self.bias)
        out._add_set = dict(self._add_set)
        out._remove_set = dict(self._remove_set)
        return out


class ORSet:
    """Observed-Remove Set with unique per-add tags and add-wins concurrency semantics."""

    def __init__(self, node_id: str) -> None:
        self.node_id = node_id
        self._seq = 0
        self._adds: dict[Hashable, set[tuple[str, int]]] = {}
        self._tombstones: set[tuple[str, int]] = set()

    def add(self, element: Hashable) -> tuple[str, int]:
        self._seq += 1
        tag = (self.node_id, self._seq)
        self._adds.setdefault(element, set()).add(tag)
        return tag

    def remove(self, element: Hashable) -> None:
        tags = self._adds.get(element)
        if tags:
            self._tombstones.update(tags)

    def contains(self, element: Hashable) -> bool:
        tags = self._adds.get(element)
        if not tags:
            return False
        return bool(tags - self._tombstones)

    def elements(self) -> set[Hashable]:
        return {e for e in self._adds if self.contains(e)}

    def merge(self, other: ORSet) -> None:
        for elem, tags in other._adds.items():
            self._adds.setdefault(elem, set()).update(tags)
            for nid, seq in tags:
                if nid == self.node_id and seq > self._seq:
                    self._seq = seq
        self._tombstones.update(other._tombstones)
        for nid, seq in other._tombstones:
            if nid == self.node_id and seq > self._seq:
                self._seq = seq

    def merged(self, other: ORSet) -> ORSet:
        out = self.copy()
        out.merge(other)
        return out

    def known_tags(self) -> tuple[set[tuple[str, int]], set[tuple[str, int]]]:
        all_adds: set[tuple[str, int]] = set()
        for tags in self._adds.values():
            all_adds.update(tags)
        return all_adds, set(self._tombstones)

    def delta_since(
        self,
        peer_known_tags: set[tuple[str, int]],
        peer_tombstones: set[tuple[str, int]],
    ) -> ORSet:
        delta = ORSet(self.node_id)
        for elem, tags in self._adds.items():
            unseen = tags - peer_known_tags - peer_tombstones
            if unseen:
                delta._adds[elem] = set(unseen)
        delta._tombstones = self._tombstones - peer_tombstones
        return delta

    def copy(self, node_id: str | None = None) -> ORSet:
        target = self.node_id if node_id is None else node_id
        out = ORSet(target)
        max_seq = self._seq if target == self.node_id else 0
        for tags in self._adds.values():
            for nid, seq in tags:
                if nid == target and seq > max_seq:
                    max_seq = seq
        for nid, seq in self._tombstones:
            if nid == target and seq > max_seq:
                max_seq = seq
        out._seq = max_seq
        out._adds = {elem: set(tags) for elem, tags in self._adds.items()}
        out._tombstones = set(self._tombstones)
        return out
