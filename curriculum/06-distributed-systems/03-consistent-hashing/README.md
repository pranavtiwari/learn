# Lesson 06-03: Partitioning & Consistent Hashing

**Track:** `06-distributed-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 75 min

---

## 1. Why This Matters

Once a dataset or request rate outgrows a single machine, you must **partition** (shard) keys across $N$ servers. Every storage node, cache client, and RPC router needs a fast, deterministic rule that maps any key $k$ to an owning server without consulting a central directory on every lookup.

The naive rule—`server = hash(key) % N`—works only while $N$ is frozen. The instant you add one server to handle traffic or lose one node to a hardware crash, $N$ changes to $N \pm 1$. Because modular arithmetic wraps globally, virtually every key changes remainder: roughly $\frac{N}{N+1}$ of the keyspace remaps (over 80% in a 5-node cluster, and 99% in a 100-node cluster). In a cache tier that triggers a catastrophic **thundering herd** against the backing database; in a stateful store it triggers terabytes of cross-rack data migration right when the cluster is already degraded.

**Consistent hashing**, introduced by Karger et al. (1997) and popularized by Amazon Dynamo, Cassandra, and Envoy/Memcached, decouples key placement from cluster size $N$. When a node joins or leaves, only $\approx \frac{1}{N}$ of the keys move—the theoretical minimum—and only the neighbors of the affected tokens need to transfer ownership. Implementing the ring with virtual nodes from scratch reveals the exact geometry behind balanced sharding, replication preference lists, and hot-spot avoidance.

---

## 2. Core Mental Model

### The Hash Ring Geometry

Imagine the output range of a 32-bit unsigned hash function—`[0, 2^32 - 1]`—bent into a closed circle where `2^32 - 1` wraps seamlessly back to `0`. Both **node tokens** and **keys** are mapped into this same integer space:

```text
                   0 / 2^32
                 .--- * ---.   <-- key "user:42" hashes to pos=110
            nodeC#1        nodeA#0 (pos=150)  <-- clockwise walk hits nodeA
          /                 \
    nodeB#1                 nodeA#1
          \                 /
           nodeC#0 --- nodeB#0
```

To locate the owner of `key`:
1. Compute `h = hash(key)` in `[0, 2^32 - 1]`.
2. Binary-search the sorted slice of ring positions for the **first** token `pos >= h`.
3. If `h` is larger than every token on the ring, **wrap around** to index `0` (the smallest token).

Lookup runs in $O(\log(N \cdot V))$ time via binary search, where $N$ is the number of physical nodes and $V$ is the virtual-node count per node.

### Why Virtual Nodes (Vnodes) Are Essential

Placing each physical server at only **one** position on the ring fails badly for small clusters:
- **Load skew:** With 4 random points on a circle, the largest arc can easily span 45%–60% of the keyspace while the smallest gets 5%.
- **Cascade on failure:** When one node dies, 100% of its traffic shifts to its single clockwise neighbor—doubling that neighbor's load and risking a cascading failure.

**Virtual nodes** solve both problems by assigning each physical node `vnodes` independent tokens (for example, hashing `"nodeA#0"`, `"nodeA#1"`, ..., `"nodeA#99"`):

| Property | 1 Point per Node | `V` Virtual Nodes per Node (`V = 100–200`) |
|---|---|---|
| Key distribution std. dev. | High ($\approx 50\%$ skew on small $N$) | Drops as $O(1 / \sqrt{V})$ ($\approx 5\%–10\%$ at $V=100$) |
| Failure blast radius | 100% dumped on 1 neighbor | Spread across $\approx$ all surviving nodes ($1/(N-1)$ each) |
| Heterogeneous hardware | Cannot weight nodes | Assign proportional `vnodes` per server capacity |
| Memory / lookup cost | $O(N)$ | $O(N \cdot V)$ tokens (still tiny: 10k nodes $\times$ 100 = 1M uint32s) |

### Worked Trace: Adding, Removing, and Building a Preference List

Suppose `vnodes = 2` and hashes land at these sorted 32-bit positions:

```text
Sorted ring: [100 -> A,  250 -> B,  400 -> A,  700 -> C,  850 -> B,  950 -> C]
```

- **Lookup `GetNode("k1")`** where `hash("k1") = 300`:
  - First token $\ge 300$ is `400 -> A`. Owner is `"A"`.
- **Lookup `GetNode("k2")`** where `hash("k2") = 980`:
  - No token $\ge 980$; wrap around to index `0` (`100 -> A`). Owner is `"A"`.
- **Replication preference list `GetNodes("k1", 3)`** (`hash("k1") = 300`):
  1. `400 -> A` (new physical node: `["A"]`)
  2. `700 -> C` (new physical node: `["A", "C"]`)
  3. `850 -> B` (new physical node: `["A", "C", "B"]`) — reached `count = 3`, stop!
  Notice that if `500` had been another vnode for `"A"`, we would **skip** it so all 3 replicas land on distinct physical machines rather than putting two copies of `"k1"` on `"A"`.
- **Remove `"B"`:** Tokens `250` and `850` leave the ring. Keys in `(100, 250]` shift to `"A"` (`400`) and keys in `(700, 850]` shift to `"C"` (`950`); keys owned by `"A"` and `"C"` do not move at all.

### Alternatives: Ring vs. Rendezvous Hashing vs. Jump Hash

- **Hash Ring with Vnodes:** Fast $O(\log(NV))$ routing, supports arbitrary node names and replication preference lists, moderate memory for token array.
- **Rendezvous (HRW) Hashing:** Computes `score(key, node)` for every node and picks the max—zero ring state, trivial weighting, but $O(N)$ per lookup.
- **Jump Consistent Hash:** Zero memory and $O(\ln N)$ speed, but only works when nodes are numbered `0..N-1` and cannot remove an arbitrary middle node without renumbering.

### Failure Modes & Edge Cases

- **Hash collisions across vnodes:** Two different `"node#i"` labels can collide in 32-bit space (especially with weak hashes or large rings). Use a well-distributed hash like FNV-1a (`hash/fnv`) or SHA-256 truncation, and handle duplicate positions deterministically (e.g., reject/rehash or deduplicate cleanly without losing physical node tracking).
- **Duplicate physical nodes in `GetNodes`:** Walking the ring without a `seen` set can return `["nodeA", "nodeA", "nodeB"]`, destroying fault tolerance by placing multiple replicas on one machine. Also cap iterations at `len(tokens)` (or `min(count, numPhysicalNodes)`) so requesting `count > numPhysicalNodes` terminates cleanly instead of spinning forever.
- **Empty ring & degenerate inputs:** `GetNode` on an empty ring must return `("", false)`. `GetNodes` on an empty ring or with `count <= 0` must return empty/nil without panicking. `AddNode` must be **idempotent** (calling `AddNode("A")` twice must not double `"A"`'s vnodes), and `RemoveNode("missing")` must be a safe no-op.
- **Hot keys:** Consistent hashing balances the *number* of keys per node, not per-key request traffic. A celebrity key receiving 100k QPS still hits one primary node (solved above the ring via read replicas, local caching, or key salting).
- **Thread safety:** Concurrent readers (`GetNode`, `GetNodes`) and topology writers (`AddNode`, `RemoveNode`) share the ring via `sync.RWMutex`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 06-03
```

Open `work/06-03/ring.go` (package `consistenthash`) and implement `Ring`:

1. **`NewRing(vnodes int) *Ring`** — initializes a thread-safe consistent hash ring with `vnodes` virtual nodes per physical node (already defaults to `100` when `vnodes <= 0`).
2. **`(r *Ring) AddNode(node string)`** — idempotently registers `node` and inserts its `vnodes` hashed positions into the sorted ring (maintaining a sorted token slice and token-to-node mapping).
3. **`(r *Ring) RemoveNode(node string)`** — removes `node` and all of its virtual nodes from the ring (no-op if `node` is not present).
4. **`(r *Ring) GetNode(key string) (string, bool)`** — hashes `key`, finds the first clockwise token $\ge h$ (wrapping around to `0`), and returns `(node, true)`, or `("", false)` if the ring is empty.
5. **`(r *Ring) GetNodes(key string, count int) []string`** — walks clockwise from `hash(key)` (wrapping as needed) and collects up to `count` **distinct** physical nodes for replication preference lists.

Run the automated test suite:
```bash
./learn test 06-03
```

---

## 4. Further Reading
- DeCandia et al., *Dynamo: Amazon's Highly Available Key-value Store* (SOSP 2007) — [papers/dynamo.md](../../../papers/dynamo.md)
- David Karger et al., *Consistent Hashing and Random Trees: Distributed Caching Protocols for Relieving Hot Spots on the World Wide Web* (STOC 1997)
- John Lamping & Eric Veach, *A Fast, Minimal Memory, Consistent Hash Algorithm* (Google, 2014) — Jump Consistent Hash
- Avinash Lakshman & Prashant Malik, *Cassandra: A Decentralized Structured Storage System* (LADIS 2009)
