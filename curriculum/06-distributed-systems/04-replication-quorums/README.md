# Lesson 06-04: Replication: Leader-Follower & Dynamo Quorums

**Track:** `06-distributed-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min

> Reference: Pair this lesson with [Dynamo: Amazon's Highly Available Key-value Store](../../../papers/dynamo.md).

---

## 1. Why This Matters

Leaderless Dynamo-style databases (Amazon Dynamo, Apache Cassandra, ScyllaDB, Riak) let clients read and write **even when nodes are down**, while giving engineers a dial between latency, availability, and consistency: **$R + W > N$**.

In this lesson, you'll build a simulated multi-node Dynamo cluster implementing every mechanism from the Dynamo paper:
1. **Strict & Tunable Quorums ($N, R, W$):** Why $R + W > N$ guarantees read/write overlap.
2. **Read Repair:** Healing stale replicas automatically during `Get()` reads.
3. **Sloppy Quorums & Hinted Handoff:** Keeping writes available during temporary partitions without losing updates once owners recover.
4. **Anti-Entropy Merkle Sync:** Detecting and reconciling silent replica divergence across key ranges.

---

## 2. Core Mental Model

```text
Write(key, val) -> Primary Preference List [N1, N2, N3]
  Strict Quorum:  must ack >= W of {N1, N2, N3}
  Sloppy Quorum:  if N2 is down, store hint(for=N2) on healthy fallback N4!
                    └─> FlushHints() replays hint to N2 once N2 recovers.

Read(key) -> Query R (or N) preference replicas
  ├─ Pick highest Version among >= R responses
  └─ Read Repair: push latest VersionedValue to any stale responder!
```

### Why Anti-Entropy Needs Merkle Trees
Read repair only fixes keys that clients *actually read*. Cold keys that suffered missed writes or disk corruption drift silently. Each node hashes key buckets into a binary **Merkle Tree**; `AntiEntropySync(nodeA, nodeB)` compares root hashes → bucket hashes → individual keys, repairing only differing buckets!

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 06-04
```

Open `work/06-04/quorum.go` and implement `Cluster`:
1. `NewCluster(cfg ClusterConfig) (*Cluster, error)` — validate `N > 0`, `1 <= R, W <= N`, and `len(Nodes) >= N`.
2. `(c *Cluster) SetNodeHealth(node string, up bool)` — toggle simulated node availability.
3. `(c *Cluster) Put(key string, value []byte) error` — assign cluster-wide monotonic `Version`, route to preference list of size `N` via consistent/FNV ring order:
   - If `SloppyQuorum == false`: require `>= W` healthy preference nodes, else return `ErrQuorumUnavailable`.
   - If `SloppyQuorum == true`: spill missing replicas clockwise from `(start + N) % len(Nodes)` to healthy fallback nodes as hints (still require `>= W` total acks).
4. `(c *Cluster) Get(key string) (VersionedValue, error)` — require `>= R` healthy preference nodes (or `ErrQuorumUnavailable`), return highest `Version` (or `ErrNotFound`), and **read-repair** any stale healthy replicas inline before returning.
5. `(c *Cluster) FlushHints() int` — deliver stored hints to recovered intended owners (keeping newer versions if owner already has higher version), returning count delivered.
6. `(c *Cluster) AntiEntropySync(nodeA, nodeB string) int` — compare Merkle-tree bucket hashes between `nodeA` and `nodeB` scoped strictly to keys whose preference list contains **both** `nodeA` and `nodeB`, syncing newest versions bidirectionally and returning keys repaired.
7. `(c *Cluster) DirectRead(node, key string) (VersionedValue, bool)` — inspect a node's raw local state (used to verify read repair & anti-entropy).

> Note: `Cluster` is thread-safe (`sync.Mutex`) and simulates an in-memory coordinator with monotonic versions and per-key preference lists; Merkle anti-entropy only reconciles keys co-owned by the pair `(nodeA, nodeB)`.

Run the automated test suite:
```bash
./learn test 06-04
```

---

## 4. Further Reading
- DeCandia et al., *Dynamo: Amazon's Highly Available Key-value Store* (SOSP 2007) — [papers/dynamo.md](../../../papers/dynamo.md)
- Martin Kleppmann, *Designing Data-Intensive Applications*, Chapter 5 (Replication)
