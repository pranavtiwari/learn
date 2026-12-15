# Paper Distillation: *Conflict-Free Replicated Data Types (CRDTs)*

**Authors:** Marc Shapiro, Nuno Preguiça, Carlos Baquero & Marek Zawirski (*SSS*, 2011) | **Difficulty:** L3 (Systems Engineer)  
**Paired Lessons:** `15-01` (CRDTs from Scratch), [`06-02`](../curriculum/06-distributed-systems/02-logical-vector-clocks/README.md)

---

## 1. The Core Problem

Local-first apps, multiplayer editors (Figma, Linear, Apple Notes), and edge caches let users edit state **offline or simultaneously across regions** without waiting for a central consensus round-trip.

When those replicas reconnect and exchange updates in arbitrary order (possibly duplicated or delayed), how can we guarantee **every replica converges to the exact same state** without consensus or manual conflict prompts?

---

## 2. Key Mechanisms & Trade-offs

- **Join-Semilattice Math (State-Based / CvRDT):**
  - Define a `merge(stateA, stateB)` function that is:
    1. **Commutative:** `merge(A, B) == merge(B, A)` (arrival order doesn't matter)
    2. **Associative:** `merge(merge(A, B), C) == merge(A, merge(B, C))` (grouping doesn't matter)
    3. **Idempotent:** `merge(A, A) == A` (duplicate/replayed messages are harmless!)
  - Any data structure obeying these three laws achieves **Strong Eventual Consistency** automatically!
- **Essential CRDT Building Blocks:**
  - **G-Counter (Grow-Only):** Map `{node_id: count}`; `merge` takes element-wise `max`.
  - **PN-Counter:** Two G-Counters (`increments`, `decrements`); value is `sum(P) - sum(N)`.
  - **OR-Set (Observed-Remove Set):** Tags each `add(x)` with a unique ID; `remove(x)` only removes IDs that replica has *observed*—fixing the add/remove race where `LWW-Set` loses concurrent re-adds.
- **Op-Based (CmRDT) vs. State-Based (CvRDT):** Op-based sends tiny deltas (needs reliable causal broadcast); State-based works over unreliable gossip (needs larger state or delta-CRDTs).

---

## 3. Production Failure Modes & Subtle Gotchas

- **Tombstone Metadata Bloat:** Collaborative text CRDTs (RGA/Yjs/Automerge) remember deleted character IDs so concurrent inserts anchor properly—naive implementations leak memory forever without garbage-collection epochs.
- **Clocks in LWW-Registers:** Using unsynchronized client wall clocks in a `Last-Write-Wins` register lets one user with a clock set to year 2099 overwrite everyone else forever! (Use **Hybrid Logical Clocks**.)

---

## 4. Engineer's Takeaway
> If you design replicated state around **commutative, associative, and idempotent** merge operations, network delays, reordering, and duplicate retries cease to be correctness bugs.
