# 15-01: CRDTs from Scratch (G-Counter, LWW-Element-Set & Collaborative State)

Collaborative apps, offline-first editors, and multi-region Edge stores cannot run a synchronous consensus round trip on every keystroke or toggle. Users must be able to mutate local state while disconnected and still converge to the **exact same state** once updates arrive over unreliable, reordering networks.

**State-based Conflict-Free Replicated Data Types (CvRDTs)** achieve **Strong Eventual Consistency (SEC)** mathematically: any two replicas that have received the same unordered set of updates converge without coordination because `merge(a, b)` forms a **join-semilattice**.

## Learning Objectives
- Verify join-semilattice laws (associative, commutative, idempotent merge) across arbitrary network reorderings.
- Compare LWW-Element-Set vs. Observed-Remove Set (OR-Set) semantics under concurrent add/remove.
- Synchronize replicas incrementally via delta-state CRDTs.

## Join-Semilattice Laws

For a `merge` operation $\sqcup$ over states $a, b, c \in S$:

```
  1. Commutativity:  a ⊔ b = b ⊔ a             (message arrival order does not matter)
  2. Associativity:  (a ⊔ b) ⊔ c = a ⊔ (b ⊔ c) (gossip tree / partition shape does not matter)
  3. Idempotency:    a ⊔ a = a                 (duplicate message delivery is harmless)
```

```
           [ {A:2, B:1} ]   <── join (elementwise max)
            /          \
   [ {A:2, B:0} ]    [ {A:1, B:1} ]
            \          /
           [ {A:0, B:0} ]
```

## Four Core CRDTs Compared

| Structure | State Representation | Conflict / Concurrent Semantics | Weak Spot |
| :--- | :--- | :--- | :--- |
| `GCounter` | `{node_id -> count}` | Elementwise `max`; value is $\sum c_i$ | Monotonic increments only |
| `PNCounter` | Pair `(P: GCounter, N: GCounter)` | `P.value() - N.value()` | Value cannot be bounded below zero offline |
| `LWWElementSet` | `add_ts[e]`, `rem_ts[e]` + `bias` | Higher timestamp wins; `bias` breaks exact ties | **Clock skew:** concurrent add with slower clock loses to older-in-real-time remove |
| `ORSet` | `adds[e] -> {(node_id, seq)}`, `tombstones` | Remove tombstones *only* observed tags -> **add-wins** without synchronized clocks! | Tombstone metadata accumulates without compaction |

## Why Delta-State CRDTs Matter

Shipping the entire replica state on every gossip tick wastes bandwidth ($O(N)$ per sync even when only one counter changed). **Delta-state CRDTs** compute a minimal diff `delta_since(peer_state)` containing only entries strictly newer than what the peer already observed—retaining all three semilattice laws!

## What You Will Build

In `crdts.py`, implement four state-based CRDT classes in pure Python 3.9+ stdlib:

- **`GCounter`:** Grow-only distributed counter with `increment`, `value`, `state` (returning a fresh dict filtered to strictly positive counts `> 0`), `merge`, `merged`, `delta_since`, and `copy`.
- **`PNCounter`:** Increment/decrement counter built from two `GCounter`s (`P` and `N`).
- **`LWWElementSet`:** Last-Writer-Wins set with configurable `"add"` vs. `"remove"` tie-breaking bias (merging sets with different biases raises `ValueError`).
- **`ORSet`:** Observed-Remove Set tagging every `add` with a unique `(node_id, seq)` pair and supporting causal `tombstones` + incremental `delta_since` synchronization.

## Verification

```bash
./learn start 15-01
./learn test 15-01
```

Further reading: [crdts.md](../../../papers/crdts.md) and [lamport-clocks.md](../../../papers/lamport-clocks.md).
