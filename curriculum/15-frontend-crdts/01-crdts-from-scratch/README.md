# Lesson 15-01: CRDTs from Scratch (G-Counter, LWW-Element-Set & Collaborative State)

**Track:** `15-frontend-crdts` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 06-02

> Reference: [`papers/crdts.md`](../../../papers/crdts.md) and [`papers/lamport-clocks.md`](../../../papers/lamport-clocks.md) — Strong Eventual Consistency and logical time.

---

## 1. Why This Matters

Collaborative apps (Figma, Linear, Apple Notes), offline-first mobile clients, and multi-region edge caches (Riak, Redis Active-Active, Automerge) cannot afford a synchronous consensus round trip on every keystroke or toggle. When a user edits offline or two edge regions accept concurrent writes during a partition, every replica must remain locally writable and still converge to the **exact same state** once updates arrive over a network that drops, duplicates, and reorders messages.

Naive replication fails under those conditions. Two replicas that read `count = 5`, both increment to `6`, and overwrite each other lose an update; replaying a `+1` delta twice under at-least-once delivery double-counts; and last-write-wins over wall-clock timestamps silently drops newer edits whenever one device's clock lags.

**State-based Conflict-Free Replicated Data Types (CvRDTs)** solve this mathematically: by structuring replica state and `merge` as a **join-semilattice**, any two replicas that receive the same unordered set of updates converge deterministically without locks or consensus (**Strong Eventual Consistency**). In this lesson you will:

- Verify the join-semilattice laws (commutativity, associativity, idempotency) across arbitrary network reorderings.
- Compare **LWW-Element-Set** vs. **Observed-Remove Set (OR-Set)** semantics under concurrent add/remove operations.
- Synchronize replicas incrementally via **delta-state CRDTs** without shipping full state on every gossip tick.

---

## 2. Core Mental Model

### 2.1 Join-Semilattice Laws and Strong Eventual Consistency

A state-based CRDT pairs a state domain $S$ with a partial order $\le$ and a merge operator $\sqcup : S \times S \to S$ computing the **least upper bound**. For convergence under arbitrary gossip topologies and at-least-once delivery, $\sqcup$ must satisfy three algebraic laws for all $a, b, c \in S$:

```text
1. Commutativity:  a ⊔ b = b ⊔ a             (arrival order does not matter)
2. Associativity:  (a ⊔ b) ⊔ c = a ⊔ (b ⊔ c) (gossip tree shape does not matter)
3. Idempotency:    a ⊔ a = a                 (duplicate delivery is harmless)
```

Every local mutation advances state monotonically ($s \le s'$), and merging two states yields a state $\ge$ both inputs:

```text
           [ {A:2, B:1} ]   <── join (elementwise max)
            /          \
   [ {A:2, B:0} ]    [ {A:1, B:1} ]
            \          /
           [ {A:0, B:0} ]
```

Because $\sqcup$ is associative, commutative, and idempotent, any gossip graph—chain, star, or partitioned island healing hours later—folds all states into the same least upper bound.

### 2.2 Counters: G-Counter and PN-Counter

A single integer cannot be a CvRDT: `max(6, 6) = 6` drops concurrent increments from different replicas, while `a + b` violates idempotency (`6 + 6 = 12`). **`GCounter`** solves this by giving each node its own slot in a vector `{node_id -> count}`:

- **Local mutation:** `increment(amount)` adds `amount` **only** to `self._counts[self.node_id]`.
- **Merge:** elementwise `max` across all node IDs (`self._counts[k] = max(self._counts.get(k, 0), other._counts.get(k, 0))`).
- **Query:** `value()` returns `sum(self._counts.values())`.

To support decrements without breaking monotonicity, **`PNCounter`** pairs two `GCounter`s: `P` for increments and `N` for decrements. `decrement(amount)` increments `N[node_id]`, `merge` merges `P` and `N` independently, and `value()` computes `P.value() - N.value()`. Trade-off: `PNCounter` cannot enforce `value() >= 0` offline—two partitioned replicas both seeing `1` can decrement to `0` and merge to `-1`.

### 2.3 Set Semantics: LWW-Element-Set vs. OR-Set

Sets expose the hardest concurrency question in distributed state: if Replica A removes `"x"` while Replica B concurrently adds `"x"`, should `"x"` be in the merged set?

| Structure | State Representation | Concurrent Add/Remove Semantics | Weak Spot |
| :--- | :--- | :--- | :--- |
| `GCounter` | `{node_id -> count}` | Elementwise `max`; value is $\sum c_i$ | Monotonic increments only |
| `PNCounter` | Pair `(P: GCounter, N: GCounter)` | `P.value() - N.value()` | Cannot enforce `>= 0` bound offline |
| `LWWElementSet` | `add_set[e]`, `rem_set[e]` + `bias` | Higher timestamp wins; `bias` breaks ties | **Clock skew:** slower clock loses to older-in-real-time remove |
| `ORSet` | `adds[e] -> {(node_id, seq)}`, `tombstones` | Remove tombstones *only* observed tags (**add-wins**) | Tombstone metadata grows monotonically |

**`LWWElementSet`** stores maximum timestamps per element in `_add_set` and `_remove_set`, merging by elementwise `max`. Membership holds iff `e in _add_set` and either `e not in _remove_set`, `add_ts > rem_ts`, or `add_ts == rem_ts` with `bias == "add"`.

Why physical clocks betray you: if Replica A (fast clock `t = 100`) removes `"milk"`, and ten seconds later Replica B (slow clock `t = 95`) adds `"milk"`, merging yields `_add_set["milk"] = 95` and `_remove_set["milk"] = 100`—B's newer add silently vanishes!

**`ORSet` (Observed-Remove Set)** achieves **add-wins** without synchronized clocks using causal tags:

1. `add(element)` increments `_seq`, mints a unique tag `(node_id, _seq)`, and inserts it into `_adds[element]`.
2. `remove(element)` copies **only tags currently in `_adds[element]`** into `_tombstones`.
3. `contains(element)` holds iff `_adds[element] - _tombstones` is non-empty.

Trace concurrent add and remove from `{"x"}` with tag `(A, 1)`:

```text
Synced:      A: adds[x]={(A,1)}, tomb={}    | B: adds[x]={(A,1)}, tomb={}
Concurrent:  A.remove("x") -> tomb={(A,1)}  | B.add("x") -> adds[x]={(A,1), (B,1)}
Merged:      adds[x] = {(A,1), (B,1)},   tombstones = {(A,1)}  ==>  {(B,1)} lives (add-wins!)
```

`ORSet.merge` also advances `self._seq` whenever incoming tags or tombstones carry `self.node_id` with a higher `seq`, preventing tag reuse after snapshot restores.

### 2.4 Delta-State CRDTs

Shipping full state on every gossip tick costs $O(N)$ even when one key changed. **Delta-state CRDTs** compute a minimal fragment—itself a valid CRDT—holding only updates unseen by the peer:

- `GCounter.delta_since(peer_state)` emits `{k: v}` where `v > peer_state.get(k, 0)`.
- `ORSet.delta_since(peer_known_tags, peer_tombstones)` emits add tags not in `peer_known_tags | peer_tombstones` plus `_tombstones - peer_tombstones`.

Because deltas are valid lattice elements, `peer.merge(delta)` stays associative, commutative, and idempotent across reordered or duplicate deliveries.

### 2.5 Failure Modes & Edge Cases

- **Negative increments:** `GCounter.increment` and `PNCounter.increment`/`decrement` raise `ValueError` for `amount < 0` to preserve monotonicity.
- **State encapsulation:** `GCounter.state()` returns a fresh `dict` filtered to `v > 0`, preventing callers from mutating internal state or observing zero entries.
- **Mismatched LWW biases:** `LWWElementSet` rejects any `bias` outside `("add", "remove")` and raises `ValueError` when merging sets with different biases (mixing biases breaks commutativity).
- **Stale LWW timestamps:** `add(e, ts)` and `remove(e, ts)` overwrite an existing timestamp only when `ts > prev`.
- **Unobserved OR-Set removes & tombstone growth:** `ORSet.remove(e)` on an absent element is a no-op. Without causal garbage collection, tombstones grow monotonically over time.
- **Independent copies:** `copy(node_id=...)` clones internal dicts/sets so mutating a copy never leaks into the original replica.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 15-01
```

Open `work/15-01/crdts.py` and implement the four state-based CRDT classes in pure Python 3.9+ stdlib:

1. **`GCounter(node_id, counts=None)`** — `increment(amount=1)` (reject negatives), `value()`, `state()` (fresh dict with counts `> 0`), `merge(other)`, `merged(other)`, `delta_since(peer_state)`, and `copy(node_id=None)`.
2. **`PNCounter(node_id)`** — backed by two `GCounter`s (`_p`, `_n`), implementing `increment(amount=1)`, `decrement(amount=1)`, `value()`, `merge(other)`, `merged(other)`, and `copy(node_id=None)`.
3. **`LWWElementSet(bias="add")`** — validate `bias in ("add", "remove")`; implement `add(element, timestamp)`, `remove(element, timestamp)`, `contains(element)`, `elements()`, `merge(other)` (raise `ValueError` on bias mismatch), `merged(other)`, and `copy()`.
4. **`ORSet(node_id)`** — `add(element) -> (node_id, seq)`, `remove(element)` (tombstones currently observed tags), `contains(element)`, `elements()`, `merge(other)` (advancing `_seq` if tags/tombstones for `self.node_id` exceed it), `merged(other)`, `known_tags() -> (all_add_tags, tombstones)`, `delta_since(peer_known_tags, peer_tombstones)`, and `copy(node_id=None)`.

Run the automated test suite:

```bash
./learn test 15-01
```

---

## 4. Further Reading

- M. Shapiro, N. Preguiça, C. Baquero & M. Zawirski, *Conflict-Free Replicated Data Types* (SSS 2011) — the foundational CvRDT/CmRDT formalization. Distilled in [`papers/crdts.md`](../../../papers/crdts.md).
- L. Lamport, *Time, Clocks, and the Ordering of Events in a Distributed System* (CACM 1978) — why physical clocks fail under skew and how logical counters order events. Distilled in [`papers/lamport-clocks.md`](../../../papers/lamport-clocks.md).
- P. S. Almeida, A. Shoker & C. Baquero, *Delta State Replicated Data Types* (JPDC 2018) — formalizing $\delta$-mutators and anti-entropy gossip.
- M. Kleppmann, *Designing Data-Intensive Applications*, Chapter 5 ("Replication") — multi-leader conflict resolution and automatic merge semantics in production stores.
