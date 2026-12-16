# Hints for 15-01: CRDTs from Scratch

## Level 1 — Semilattice Merge Rules and Safe Copies

- Make sure `merge(other)` mutates `self` in place without aliasing `other`'s dictionaries or tag sets, and `merged(other)` returns a fresh copy without mutating either input!
- In `GCounter`: take `max(self._counts.get(k, 0), other._counts.get(k, 0))` across the union of node keys, reject negative `amount` in `increment` with `ValueError`, and filter `state()` to entries with strictly positive counts (`v > 0`).
- In `PNCounter`: compose `_p = GCounter(node_id)` and `_n = GCounter(node_id)`. `value()` is simply `self._p.value() - self._n.value()`, and `merge` merges both `_p` and `_n`.

## Level 2 — LWW Bias and OR-Set Causal Tags

- In `LWWElementSet`:
  - `add(elem, ts)` stores `max(existing, ts)` in `_add_set` (never overwrite a higher timestamp with a stale lower one!).
  - Same for `remove(elem, ts)` in `_remove_set`.
  - In `contains(elem)`: absent from `_add_set` -> `False`; absent from `_remove_set` -> `True`; otherwise `add_ts > rem_ts` or `(add_ts == rem_ts and self.bias == "add")`.
  - In `merge(other)`: raise `ValueError` if `self.bias != other.bias`.
- In `ORSet`:
  - Keep `_adds: dict[Hashable, set[tuple[str, int]]]` and `_tombstones: set[tuple[str, int]]`.
  - On `add(elem)`, increment `_seq`, mint `(self.node_id, self._seq)`, add it to `_adds[elem]`, and return the tag.
  - On `remove(elem)`, move every currently present tag in `_adds.get(elem, ())` into `_tombstones` (so tombstones remain part of the join-semilattice under concurrent/out-of-order merges!).
  - An element is present iff `bool(_adds.get(elem, set()) - _tombstones)`.

## Level 3 — Delta-State CRDT Computation

- For `GCounter.delta_since(peer_state)`: build a dict `{k: v for k, v in self._counts.items() if v > peer_state.get(k, 0)}` and wrap it in a new `GCounter(self.node_id, delta_counts)`. Merging that delta into `peer` yields the exact same counts as `peer.merge(self)`.
- For `ORSet.delta_since(peer_known_tags, peer_tombstones)`:
  - Include each `(elem, tag)` pair where `tag not in peer_known_tags and tag not in peer_tombstones` inside `delta._adds[elem]`.
  - Include every tombstone `t in self._tombstones` where `t not in peer_tombstones` inside `delta._tombstones`.
  - Because union is associative, commutative, and idempotent, merging `delta` even out of order or repeatedly preserves convergence!
