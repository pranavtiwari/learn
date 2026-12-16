# Lesson 06-02: Logical Clocks, Causality & Vector Clocks

**Track:** `06-distributed-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 75 min

---

## 1. Why This Matters

Physical clocks lie in distributed systems. Oscillators drift, NTP steps or slews clocks asynchronously, VMs pause during live migration or GC, and leap seconds can make `time.Now()` jump **backward**. Ordering writes with wall-clock timestamps ("last-write-wins") lets a lagging node silently overwrite newer committed data.

Because nodes share no global clock, the right question is not *"At what millisecond did event A happen?"* but **causal ordering**: *"Could A have influenced B, or were they concurrent?"* Lamport (1978) formalized this **happens-before** relation ($a \to b$) using message passing alone. Building **Lamport clocks**, **Vector clocks**, and a **Dynamo-style causal store** from first principles reveals how systems like Dynamo and Riak detect conflicts without synchronized clocks—and why bounding vector growth matters in production.

---

## 2. Core Mental Model

### Happens-Before ($a \to b$) & Concurrency ($a \parallel b$)

The **happens-before** relation ($\to$) is the smallest transitive relation satisfying:
1. **Program order:** If $a$ precedes $b$ on the same process, $a \to b$.
2. **Message causality:** If $a$ sends a message and $b$ receives it, $a \to b$.
3. **Transitivity:** If $a \to b$ and $b \to c$, then $a \to c$.

If neither $a \to b$ nor $b \to a$, the events are **concurrent** ($a \parallel b$): neither could have influenced the other.

### Lamport Clocks (Consistent Scalar Ordering)

Each node maintains a monotonic `uint64` counter $C$:
1. **Local / send:** $C \leftarrow C + 1$ (attach $C$ to outgoing messages).
2. **Receive** timestamp $t$: $C \leftarrow \max(C, t) + 1$.

```text
Node A:  (1)────send(m1, t=1)──────────────────────►(5)
                      \                             /
Node B:                ──►(2)──►(3)──send(m2, t=3)─/
```

**Theorem:** $a \to b \implies L(a) < L(b)$. The converse is **false**: $L(x) = 1 < L(y) = 2$ on two isolated nodes does not imply $x \to y$. Lamport clocks cannot distinguish causality from concurrency.

### Vector Clocks (Exact Causality Detection)

A **Vector Clock** replaces the single scalar with a map $V : \text{nodeID} \to \mathbb{N}$ (missing entries default to `0`):
1. **Local / write event on node $i$:** $V[i] \leftarrow V[i] + 1$.
2. **Receive / merge state with remote vector $W$:** update $V[k] \leftarrow \max(V[k], W[k])$ for every key $k$, then increment $V[i]$ on the next local write.

**Theorem (Mattern & Fidge):** $a \to b \iff V(a) < V(b)$. Vector clocks are both sound *and* complete for causality. Given two vectors $A$ and $B$ (treating absent keys as `0`), there are exactly four `CausalOrder` outcomes:

| Outcome | Condition across all keys $k$ | Meaning |
|---|---|---|
| `Equal` | $A[k] = B[k]$ for all $k$ | Identical causal history |
| `Before` | $A[k] \le B[k]$ for all $k$, and $\exists k: A[k] < B[k]$ | $A \to B$ ($B$ causally dominates $A$) |
| `After` | $A[k] \ge B[k]$ for all $k$, and $\exists k: A[k] > B[k]$ | $B \to A$ ($A$ causally dominates $B$) |
| `Concurrent` | $\exists k: A[k] < B[k]$ and $\exists k': A[k'] > B[k']$ | $A \parallel B$ (conflicting branches) |

### Worked Trace: Detecting and Resolving Siblings in Dynamo

Suppose `"cart"` starts empty across replicas `n1`, `n2`, and `n3`:

```text
1. Client 1 Put("cart", "apples", "n1", nil)
   -> c1 = {n1:1}                    siblings: [("apples", {n1:1})]
2. Client 2 reads c1, writes via "n2": Put("cart", "apples,milk", "n2", c1)
   -> c2 = {n1:1, n2:1} (c1 Before c2 -> prune "apples")
                                     siblings: [("apples,milk", {n1:1, n2:1})]
3. Partition: Client 3 with stale c1 writes via "n3": Put("cart", "apples,bread", "n3", c1)
   -> c3 = {n1:1, n3:1} (n2: 1>0, n3: 0<1 -> Concurrent!)
                                     siblings: [("apples,milk", {n1:1, n2:1}), ("apples,bread", {n1:1, n3:1})]
4. Client 4 Get("cart") merges {n1:1, n2:1, n3:1}, writes reconciled value via "n1":
   -> c4 = {n1:2, n2:1, n3:1} (both c2, c3 Before c4 -> pruned!)
                                     siblings: [("apples,milk,bread", {n1:2, n2:1, n3:1})]
```

### Trade-Offs: Lamport vs. Vector vs. Dotted Version Vectors

| Mechanism | Size | Detects $a \parallel b$? | Production Use |
|---|---|---|---|
| Lamport Clock | $O(1)$ | No | Total ordering with `(counter, nodeID)` tie-break |
| Vector Clock | $O(\text{writers})$ | Yes | Causal history tracking, small replica sets |
| Dotted Version Vector | $O(\text{replicas})$ | Yes | Riak / Dynamo descendants (bounds growth by server IDs) |

### Failure Modes & Edge Cases

- **Broken antichain invariant:** `CausalStore` must never hold two versions where one dominates the other. On `Put`, siblings `Before` or `Equal` to `newClock` are pruned; if any sibling is already `After` `newClock` (stale out-of-order write), ignore the write rather than appending it.
- **Aliasing shared maps:** Storing caller-owned `context` or returning internal `*VectorClock` pointers from `Get`/`Put` causes silent corruption if the caller mutates its map later. Always deep-copy on `Put` input, `Put` return, `Get`, and `MergeReplica`.
- **Nil & missing keys:** `Merge(nil)` is a no-op; `Compare(nil)` treats `nil` as `{}` (`{n1:1}.Compare(nil) == After`, `{}.Compare(nil) == Equal`).
- **Actor explosion:** Keying clocks by ephemeral client IDs causes unbounded metadata bloat; production stores key by bounded server/replica IDs.
- **Concurrency safety:** `LamportClock` (`sync.Mutex`) and `CausalStore` (`sync.RWMutex`) must pass `go test -race`, while `VectorClock` is a caller-owned value type.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 06-02
```

Open `work/06-02/clocks.go` (package `logicalclocks`) and implement:

1. **`LamportClock`** (thread-safe via `sync.Mutex`):
   - `NewLamportClock() *LamportClock` — initializes counter to `0`.
   - `Tick() uint64` — increments counter by `1` and returns the new value.
   - `Update(received uint64) uint64` — sets counter to `max(counter, received) + 1` and returns it.
   - `Time() uint64` — returns the current counter without advancing it.
2. **`VectorClock` & `CausalOrder`** (`Equal`, `Before`, `After`, `Concurrent`):
   - `NewVectorClock() *VectorClock` — creates an initialized empty clock.
   - `Increment(nodeID string) uint64` — increments `nodeID`'s counter by `1` and returns it.
   - `Get(nodeID string) uint64` — returns `nodeID`'s counter (`0` if absent).
   - `Copy() *VectorClock` — deep copy of `entries`.
   - `Merge(other *VectorClock)` — in-place component-wise max (safe no-op if `other == nil`).
   - `Compare(other *VectorClock) CausalOrder` — compares across the union of keys (missing entries are `0`; `nil` equals empty).
   - `HappensBefore(other *VectorClock) bool` and `IsConcurrent(other *VectorClock) bool` — already wired to `Compare`.
3. **`CausalStore`** (thread-safe Dynamo-style sibling store using `VersionedValue{Value, Clock}`):
   - `NewCausalStore() *CausalStore`
   - `Put(key, value, nodeID string, context *VectorClock) *VectorClock` — copies `context` (or starts empty if `nil`), calls `Increment(nodeID)`, ignores the write if any existing sibling is `After` the new clock, otherwise prunes siblings `Before` or `Equal` to it, appends the new `VersionedValue`, and returns a defensive copy of the new clock.
   - `Get(key string) []VersionedValue` — returns defensive copies of all current siblings for `key`.
   - `MergeReplica(key string, remote []VersionedValue)` — combines local and remote versions while preserving the antichain (pruning any version strictly dominated `Before` another and deduplicating `Equal` clocks).

Run the automated test suite and benchmarks:
```bash
./learn test 06-02
./learn bench 06-02
```

---

## 4. Further Reading
- Leslie Lamport, [*Time, Clocks, and the Ordering of Events in a Distributed System*](https://lamport.azurewebsites.net/pubs/time-clocks.pdf) (CACM 1978) — [papers/lamport-clocks.md](../../../papers/lamport-clocks.md)
- DeCandia et al., *Dynamo: Amazon's Highly Available Key-value Store* (SOSP 2007) — [papers/dynamo.md](../../../papers/dynamo.md)
- Shapiro et al., *Conflict-Free Replicated Data Types* (SSS 2011) — [papers/crdts.md](../../../papers/crdts.md)
- Corbett et al., *Spanner: Google's Globally-Distributed Database* (OSDI 2012) — [papers/spanner.md](../../../papers/spanner.md) (how bounded clock uncertainty via TrueTime replaces logical clocks for external consistency)
