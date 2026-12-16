# Lesson 06-04: Replication: Leader-Follower & Dynamo Quorums

**Track:** `06-distributed-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min

> Reference: Pair this lesson with [Dynamo: Amazon's Highly Available Key-value Store](../../../papers/dynamo.md).

---

## 1. Why This Matters

Single-leader replication is simple until the leader dies or a cross-AZ fiber cut isolates it: writes stall until failover completes, and clients cannot trade consistency for availability per request. **Leaderless Dynamo-style replication**—used in Amazon Dynamo, Apache Cassandra, ScyllaDB, and Riak—removes the single-leader bottleneck by letting any coordinator accept reads and writes against a replication group of $N$ nodes.

The price of removing a single serialization point is that replicas inevitably diverge under packet loss, asymmetric partitions, and staggered restarts. Dynamo's durability and consistency story is not one mechanism; it is four mechanisms working together: **quorum intersection** ($R + W > N$) to ensure reads overlap the latest write, **read repair** to heal hot keys lazily on read, **sloppy quorums with hinted handoff** to keep writes available during transient outages, and **Merkle-tree anti-entropy** to reconcile cold keys silently in the background.

Implementing this full quorum cluster in a deterministic simulator forces you to confront every subtle interaction—like why sloppy quorums break strict $R + W > N$ overlap guarantees, why read repair must not clobber newer versions, and why pairwise Merkle sync must scope itself strictly to keys co-owned by both nodes.

---

## 2. Core Mental Model

### Tunable Quorums & Pigeonhole Overlap ($R + W > N$)

Every key maps via consistent hashing to an ordered **preference list** of $N$ distinct physical nodes (its primary owners). A client configures two thresholds:
- **$W$ (write quorum):** number of replicas that must acknowledge a `Put` before success.
- **$R$ (read quorum):** number of replicas queried on a `Get` before returning the highest-versioned value.

By the **pigeonhole principle**, whenever $R + W > N$, any read quorum of size $R$ and any write quorum of size $W$ drawn from the same $N$ preference nodes must intersect in at least $R + W - N \ge 1$ replica. That overlapping replica guarantees the read sees the latest monotonic `Version`.

```text
N = 3 preference list: [N1, N2, N3]    (W = 2, R = 2 -> R + W = 4 > 3)

Write(k, v2) -> N1 ack (v2), N2 ack (v2), N3 unreachable -> W=2 met!
Read(k)      -> N1 down, N2 responds (v2), N3 responds (v1) -> R=2 met!
                Overlap at N2 gives max version v2; Read Repair writes v2 -> N3.
```

| Configuration ($N=3$) | Overlap ($R+W>N$)? | Tolerance & Behavior |
|---|---|---|
| $W=3, R=1$ | Yes | Ultra-fast reads; any single down node blocks writes |
| $W=1, R=3$ | Yes | Ultra-fast writes; any single down node blocks reads |
| $W=2, R=2$ | Yes | Balanced: tolerates 1 node failure on both reads and writes |
| $W=1, R=1$ | **No** | Maximum availability/speed, stale reads possible until repaired |

### Read Repair & Sloppy Quorums (Hinted Handoff)

```text
Write(key, val) -> Primary Preference List [N1, N2, N3]
  Strict Quorum:  must ack >= W of {N1, N2, N3}
  Sloppy Quorum:  if N2 is down, store hint(for=N2) on healthy fallback N4!
                    └─> FlushHints() replays hint to N2 once N2 recovers.

Read(key) -> Query R (or N) preference replicas
  ├─ Pick highest Version among >= R responses
  └─ Read Repair: push latest VersionedValue to any stale responder!
```

When `SloppyQuorum` is enabled and fewer than $W$ primary preference nodes are healthy, the coordinator walks clockwise past the preference list to healthy fallback nodes and writes the value together with a **hint** naming the intended owner (`N2`). This preserves write availability ("always-writeable" Dynamo), at the cost of temporarily violating strict $R + W > N$ overlap because the fallback `N4` is not in the normal read set of `Get()`. Once `N2` recovers, `FlushHints()` replays queued hints back to `N2` (preserving newer versions if `N2` already has a higher `Version`).

### Anti-Entropy with Binary Merkle Trees

Read repair only heals keys that clients actively read. Cold keys that missed writes during an outage—or suffered silent bit-rot—remain stale indefinitely. To repair them without shipping entire databases over the network, each node hashes its co-owned key buckets into a **binary Merkle tree**:
1. Partition the shared keyspace into fixed buckets and hash `(key, version, value)` in each bucket.
2. Build parent hashes pairwise up to a single **root hash**.
3. `AntiEntropySync(nodeA, nodeB)` compares root hashes: if equal, zero keys need transfer ($O(1)$ RPC). If different, descend only into mismatched subtrees, inspect leaf buckets, and replicate the higher-versioned `VersionedValue` bidirectionally.

Crucially, `AntiEntropySync(nodeA, nodeB)` must scope its comparison strictly to keys whose preference list contains **both** `nodeA` and `nodeB`; otherwise nodes would copy keys they are not responsible for owning.

### Failure Modes & Edge Cases

- **Invalid quorum parameters:** `NewCluster` must validate `N > 0`, `1 <= R <= N`, `1 <= W <= N`, and `len(Nodes) >= N` (and deduplicate/reject invalid node configurations cleanly).
- **Version comparison & equality:** Every `Put` assigns a cluster-wide monotonic `Version` (`int64`, starting at `1`). During read repair, `FlushHints`, and `AntiEntropySync`, never overwrite a higher `Version` with a lower `Version`. Also copy `[]byte` slices defensively on write/read so caller mutations cannot corrupt stored payloads.
- **Sloppy quorum fallback exhaustion:** Even with `SloppyQuorum == true`, if the total number of healthy nodes (primary + fallbacks) is `< W`, `Put` must fail with `ErrQuorumUnavailable` and roll back or avoid partial inconsistent state.
- **All responders missing the key:** If $\ge R$ healthy preference replicas respond to `Get(key)` and none of them hold the key, return `ErrNotFound` (distinct from `ErrQuorumUnavailable`, which means fewer than $R$ healthy preference nodes were reachable).
- **Read repair target scope:** `Get` queries all healthy preference nodes (or at least $R$ of them) and pushes the winning `VersionedValue` to every healthy preference replica that returned an older version or lacked the key—so `DirectRead` on any healthy preference node observes the repaired value immediately.
- **Thread safety:** `Cluster` may be exercised concurrently by multiple goroutines; guard cluster state, hints, health flags, and node storage with `sync.Mutex`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 06-04
```

Open `work/06-04/quorum.go` (package `quorums`) and implement `Cluster`:

1. **`NewCluster(cfg ClusterConfig) (*Cluster, error)`** — validates `N > 0`, `1 <= R, W <= N`, and `len(Nodes) >= N`, initializing per-node storage, health (`up = true`), and consistent preference-list routing across `cfg.Nodes`.
2. **`(c *Cluster) SetNodeHealth(node string, up bool)`** — toggles simulated availability (`up` vs. down/partitioned) for `node`.
3. **`(c *Cluster) Put(key string, value []byte) error`** — allocates a monotonic cluster-wide `Version`, computes the `N`-node preference list via deterministic hash order:
   - When `SloppyQuorum == false`: requires $\ge W$ healthy preference nodes, else returns `ErrQuorumUnavailable`.
   - When `SloppyQuorum == true`: writes primary healthy nodes first, then spills missing replicas clockwise from `(start + N) % len(Nodes)` onto healthy fallback nodes as hints (requiring $\ge W$ total acks).
4. **`(c *Cluster) Get(key string) (VersionedValue, error)`** — requires $\ge R$ healthy preference nodes (else `ErrQuorumUnavailable`), picks the highest `Version` (or `ErrNotFound`), and read-repairs any stale/missing healthy preference replicas inline before returning.
5. **`(c *Cluster) FlushHints() int`** — delivers stored hints to recovered intended owners (keeping the higher `Version` if the owner is already newer) and returns the count delivered.
6. **`(c *Cluster) AntiEntropySync(nodeA, nodeB string) int`** — builds Merkle trees over keys co-owned by **both** `nodeA` and `nodeB`, compares bucket hashes to isolate divergent buckets, syncs the newest versions bidirectionally, and returns the number of keys repaired.
7. **`(c *Cluster) DirectRead(node, key string) (VersionedValue, bool)`** — inspects a single node's raw local store to verify read repair and anti-entropy.

Run the automated test suite:
```bash
./learn test 06-04
```

---

## 4. Further Reading
- DeCandia et al., *Dynamo: Amazon's Highly Available Key-value Store* (SOSP 2007) — [papers/dynamo.md](../../../papers/dynamo.md)
- Martin Kleppmann, *Designing Data-Intensive Applications*, Chapter 5 ("Replication")
- Peter Bailis et al., *Probabilistically Bounded Staleness for Practical Partial Quorums* (VLDB 2012)
- Apache Cassandra Architecture Docs — Hinted Handoff, Read Repair, and Merkle Anti-Entropy Repair
