# Lesson 06-03: Partitioning & Consistent Hashing

**Track:** `06-distributed-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 75 min

---

## 1. Why This Matters

When a dataset outgrows one machine, you partition (shard) keys across $N$ servers.

The naive approach—`server = hash(key) % N`—breaks catastrophically whenever a server is added or crashes: changing $N$ to $N+1$ remaps roughly $\frac{N}{N+1}$ (over 80% for 5 nodes!) of all keys at once, causing massive cache stampedes or terabytes of network reshuffling.

**Consistent Hashing** (introduced by Karger et al. at MIT and popularized by Amazon Dynamo, Cassandra, and Memcached/Envoy) reduces key movement to the theoretical minimum: only $\approx \frac{1}{N}$ of keys move when a node joins or leaves!

---

## 2. Core Mental Model

### The Hash Ring
Imagine the output space of a 32-bit hash function (`0` to $2^{32} - 1$) wrapped into a circle:
1. Both **nodes** and **keys** are hashed onto the same ring.
2. To route a key, hash it to position $p$, then walk **clockwise** until you hit the first node position $\ge p$ (wrapping around to the smallest position if $p$ is past the last node).

### Why Virtual Nodes (Vnodes) Are Essential
With only 3–5 physical servers placed once on the ring, random hash positions produce wildly uneven arcs (one server might accidentally own 50% of the ring!).

Solution: place each physical node at `vnodes` positions (e.g., `100–200` points) by hashing `"nodeA#0"`, `"nodeA#1"`, ..., `"nodeA#99"`.
- **Uniformity:** Standard deviation of key load drops by $O(1/\sqrt{\text{vnodes}})$.
- **Smooth Failover:** When `nodeA` dies, its load spreads evenly across *all* surviving nodes rather than hammering a single clockwise neighbor.

### Replication Preference Lists
To store $R$ replicas of a key (e.g., $R=3$ in Dynamo/Cassandra), continue walking clockwise from the primary vnode, collecting **distinct physical nodes** until you have $R$ unique servers (or run out of physical nodes).

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 06-03
```

Open `work/06-03/ring.go` and implement `Ring`:
1. `NewRing(vnodes int) *Ring` — initialize a ring with `vnodes` virtual nodes per physical node (default to `100` if `vnodes <= 0`).
2. `(r *Ring) AddNode(node string)` — idempotently add a physical node and its `vnodes` points to the sorted ring.
3. `(r *Ring) RemoveNode(node string)` — remove a physical node and all its virtual nodes from the ring.
4. `(r *Ring) GetNode(key string) (string, bool)` — return the primary physical node for `key` (or `"", false` if empty).
5. `(r *Ring) GetNodes(key string, count int) []string` — return up to `count` **distinct** physical nodes walking clockwise from `hash(key)` (used for replication).

Run the automated test suite:
```bash
./learn test 06-03
```

---

## 4. Further Reading
- DeCandia et al., *Dynamo: Amazon's Highly Available Key-value Store* (SOSP 2007)
- Karger et al., *Consistent Hashing and Random Trees* (STOC 1997)
