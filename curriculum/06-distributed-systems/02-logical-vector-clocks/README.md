# Lesson 06-02: Logical Clocks, Causality & Vector Clocks

**Track:** `06-distributed-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 75 min

---

## 1. Why This Matters

Physical clocks lie in distributed systems. NTP drifts, virtual machines pause during live migration, and leap seconds can make `time.Now()` jump **backward**. Using wall-clock timestamps ("last-write-wins") to order distributed writes silently drops updates whenever two nodes' clocks skew by even a few milliseconds.

Instead of asking *"What time did this happen?"*, distributed systems ask *"Did event A causally influence event B, or were they concurrent?"* **Lamport clocks** and **Vector clocks** answer that question using only causal message passing—no synchronized physical clocks required.

---

## 2. Core Mental Model

### Lamport Clocks (Total Order Compatible with Causality)
Each node maintains a monotonic integer counter $C$:
1. Before a local event or sending a message: $C \leftarrow C + 1$.
2. On receiving a message carrying timestamp $t$: $C \leftarrow \max(C, t) + 1$.

**Guarantee:** If event $a$ causally precedes $b$ ($a \to b$), then $L(a) < L(b)$.
**Limitation:** The converse is *false*—$L(a) < L(b)$ does **not** prove $a \to b$. Two independent events on different nodes can have $L(a) = 1$ and $L(b) = 2$ without knowing about each other.

### Vector Clocks (Exact Causality & Concurrency Detection)
`VectorClock` is a value-like mutable map (`entries`) intended for single-writer/caller-synchronized use (whereas `LamportClock` and `CausalStore` are safe for concurrent goroutine access). Each node tracks a vector $V$ mapping every `nodeID` to its logical counter:
1. On a local write at node $i$: increment $V[i] \leftarrow V[i] + 1$.
2. On receiving state with vector $W$: merge component-wise $V[k] \leftarrow \max(V[k], W[k])$ for all $k$, then increment $V[i]$ on the next event.

Comparing two vectors $A$ and $B$ (treating missing keys as `0`):
- **`Equal`**: $A[k] = B[k]$ for all $k$.
- **`Before`** ($A \to B$): $A[k] \le B[k]$ for all $k$, and strictly $<$ for at least one $k$.
- **`After`** ($B \to A$): $A[k] \ge B[k]$ for all $k$, and strictly $>$ for at least one $k$.
- **`Concurrent`** ($A \parallel B$): some key has $A[k] < B[k]$ and another has $A[k'] > B[k']$.

### Dynamo-Style Sibling Resolution
When a key-value store receives a write with causal `context`:
- Advance the clock: `newClock = copy(context); newClock.Increment(nodeID)`.
- Any existing version whose clock is `Before` or `Equal` to `newClock` is causally superseded and **pruned**.
- If any existing version is `After` `newClock` (strictly dominates the stale write), keep the existing versions and **do not** append `newClock`—preserving the **antichain** invariant (stored siblings are always mutually `Concurrent`).
- Otherwise, `newClock` is `Concurrent` with remaining siblings and is **appended**.
- On read, the client sees all siblings, merges their clocks, and writes back a reconciled value—collapsing the conflict back into a single version!

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 06-02
```

Open `work/06-02/clocks.go` and implement:
1. `LamportClock`:
   - `NewLamportClock() *LamportClock`
   - `Tick() uint64`, `Update(received uint64) uint64`, `Time() uint64` (thread-safe).
2. `VectorClock` and `CausalOrder` (`Equal`, `Before`, `After`, `Concurrent`):
   - `NewVectorClock() *VectorClock`
   - `Increment(nodeID string) uint64`, `Get(nodeID string) uint64`, `Copy() *VectorClock`
   - `Merge(other *VectorClock)` (component-wise max; safe when `other == nil`)
   - `Compare(other *VectorClock) CausalOrder`, `HappensBefore(other *VectorClock) bool`, `IsConcurrent(other *VectorClock) bool`
3. `CausalStore` (Dynamo-style sibling store):
   - `NewCausalStore() *CausalStore`
   - `Put(key, value, nodeID string, context *VectorClock) *VectorClock`
   - `Get(key string) []VersionedValue`
   - `MergeReplica(key string, remote []VersionedValue)`

Run the automated test suite and benchmarks:
```bash
./learn test 06-02
./learn bench 06-02
```

---

## 4. Further Reading
- Leslie Lamport, [*Time, Clocks, and the Ordering of Events in a Distributed System*](https://lamport.azurewebsites.net/pubs/time-clocks.pdf) (CACM 1978)
- DeCandia et al., *Dynamo: Amazon's Highly Available Key-value Store* (SOSP 2007)
