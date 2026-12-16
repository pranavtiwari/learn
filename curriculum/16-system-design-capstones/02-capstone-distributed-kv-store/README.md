# Lesson 16-02: Capstone: Distributed Key-Value Store (WAL + LSM + Consistent Hashing + Raft)

**Track:** `16-system-design-capstones` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 150 min
**Prerequisite:** 05-03, 06-03, 06-05

> Reference: This capstone integrates 05-01/05-03 (WAL + storage), 06-03 (consistent hashing), and 06-05 (Raft) into one fault-tolerant cluster. The cluster is a deterministic in-process simulation of the production architecture — same invariants, no sockets.

---

## 1. Why This Matters

Single-node storage engines die with their host, and single-leader databases bottleneck on one machine's CPU, memory, and disk IOPS. Production distributed stores—`etcd`, CockroachDB, TiKV, and Spanner—solve both scaling and fault tolerance by composing three primitives into a **Multi-Raft** architecture: **consistent hashing** partitions the keyspace across independent shard groups; each shard runs its own **Raft consensus group** so writes commit only after replicating to a quorum; and every replica backs its state machine with a **CRC-framed write-ahead log (WAL)** plus **atomic snapshots** so restarts recover in bounded time.

Building each component in isolation teaches the textbook rules, but production outages happen at the **seams between layers**. What happens if a partitioned leader accepts a write, appends it to its local WAL, and then loses connectivity before reaching quorum? What happens when a client retries a timed-out `Put` after the first attempt actually committed? What happens when a crashed node restarts after its leader already compacted earlier log entries into a snapshot?

This capstone wires the ring, WAL, Raft replication, snapshots, and idempotent client sessions into one cohesive in-process cluster. Exercising crashes, network partitions, log truncation, and retries against real on-disk WAL and snapshot files builds lasting systems intuition that no diagram can replace.

---

## 2. Core Mental Model

### Multi-Raft Topology & Request Path

```text
client Put/Get(key)
   │
   ▼
HashRing.Owner(key) ──► shardGroup[s] (replicas=N, odd >= 1)
                             │
                             ▼ (must have live, non-isolated leader)
                       Leader node
                         1. append LogEntry at next Index in current Term
                         2. fsync Leader WAL
                         3. replicate to healthy, non-isolated followers -> follower WAL.Append
                         4. acks >= quorum (N/2 + 1)?
                              ├── No  ──► return ErrUnavailable (do NOT commit or apply!)
                              └── Yes ──► advance commitIndex, apply to Leader KVStore,
                                          propagate commitIndex & apply on followers
```

Every shard group is a self-contained replicated state machine (`nodes shard-<i>-node-<j>`). `ShardForKey(key)` hashes `key` onto a virtual-node **HashRing** (FNV-1a 32-bit tokens) where each shard registers `vnodesPerNode` tokens and `Owner(key)` returns the clockwise successor shard. Because writes and reads flow through the shard's **leader** (`Get` rejects non-leaders or dead/partitioned shards with `ErrNoLeader` / `ErrUnavailable`), the cluster provides **linearizable** single-key semantics without distributed locking.

### Write-Ahead Log, Snapshots & Crash Recovery

Every `LogEntry{Index, Term, Op, Key, Value, ClientID, Seq}` is persisted before acknowledgment in a CRC32-framed binary WAL:

```text
┌───────────────────┬──────────────────────────┬─────────────────────┐
│ payloadLen (u32BE)│ payload (JSON/encoded)   │ crc32(payload) u32BE│
└───────────────────┴──────────────────────────┴─────────────────────┘
```

1. **Torn-tail recovery (`OpenWAL`):** On startup, `OpenWAL` reads records sequentially. The first short read, invalid length, or CRC mismatch marks a crash mid-write: replay stops cleanly and **truncates the file** back to the last valid record offset so subsequent appends remain contiguous.
2. **Snapshots (`SnapshotNode`):** Persists the node's `KVStore` state (`LastIndex`, `KV` map, and `Sessions` table) to a temp file and atomically renames it into place, then rewrites/truncates the WAL to retain only entries after `LastIndex` (storing `snapshotIndex` / `snapshotTerm` on the node).
3. **Restart & resync (`RestartNode`):** Reloads the latest snapshot (if present), replays remaining WAL entries, reopens the WAL, and—if the shard has a live leader—**reconciles logs**: any divergent uncommitted tail beyond or conflicting with the leader's log is truncated (`WAL.TruncateTo`), missing entries are appended, and the node advances its `commitIndex` and applies entries up to the leader's `commitIndex`.

### Worked Trace: Partition, Minority Failure, and Heal

Consider a 3-node shard `[n0 (leader), n1, n2]` at `commitIndex = 5, term = 1`:

1. **`IsolateNode("n0", true)`:** `n0` is partitioned from `{n1, n2}`. A client calls `Put("x", "stale")`. `n0` appends index `6` (term `1`) to its own WAL, cannot reach `n1` or `n2`, reaches only `1/3 < 2` acks, and returns `ErrUnavailable`—`n0.store` does **not** apply index `6`.
2. **`TriggerElection(shard)`:** Majority `{n1, n2}` elects `n1` in `term = 2`. Client calls `Put("x", "fresh")`: `n1` and `n2` persist index `6` (term `2`), reach quorum `2/3`, commit, and apply `"x" = "fresh"`.
3. **Heal + resync (`IsolateNode("n0", false)`, `CrashNode("n0")`, `RestartNode("n0")`):** `n0` sees leader `n1` has `(index=6, term=2) != (index=6, term=1)`, truncates index `6` from its log and WAL, appends `n1`'s entry, and applies `"x" = "fresh"`. Both sides converge with zero split-brain corruption.

### Idempotent Client Sessions (Exactly-Once Semantics)

If a client times out after a shard leader committed `PutIdempotent("cli-1", seq=7, "k", "v")` and retries with the same `(clientID, seq)`, naively re-appending would execute the operation twice. Instead, `KVStore` records `sessions[clientID] = SessionResult{Seq, Index}` when an entry applies. Before appending a new log entry, the leader checks `AppliedResult(clientID, seq)`—if already applied, it returns the original committed `Index` immediately without creating a duplicate log entry.

### Failure Modes & Edge Cases

- **Even or zero replica count / invalid shard count:** `NewCluster(dir, numShards, replicas)` must reject `numShards <= 0`, `replicas < 1`, or even `replicas` with `ErrInvalidInput` (since an even-sized group cannot guarantee unique majority intersection).
- **Unknown IDs & dead nodes:** Operations targeting unknown `nodeID` or out-of-range `shard` must return `ErrNodeNotFound` / `ErrShardNotFound`. Calling `SnapshotNode` on a crashed (`!alive`) node or `Get` on a shard whose leader is dead/isolated must return an error (`ErrNoLeader` / `ErrUnavailable`).
- **Leader lease/isolation check:** If the current leader becomes `partitioned` or `!alive`, `Put`/`Delete`/`Get` must fail cleanly rather than reading stale state from an isolated minority leader.
- **State-machine monotonicity (`KVStore.Apply`):** `Apply` must ignore entries with `e.Index <= lastApplied` (returning `false`) so log replay after WAL recovery or snapshot restore never double-applies earlier mutations.
- **Thread safety:** Public `Cluster`, `HashRing`, and `KVStore` methods are safe for concurrent goroutine calls (serialize per-shard mutations via `shardGroup.mu`).

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 16-02
```

Open `work/16-02/` (package `distkv`) and implement the four modules:

1. **`ring.go` (`HashRing`)** — FNV-1a 32-bit virtual-node ring: `NewHashRing(vnodesPerNode)`, `AddNode(id)` (idempotent; validates non-empty ID), `RemoveNode(id)`, `Owner(key) (string, bool)`, `PreferenceList(key, n) []string` (distinct physical nodes walking clockwise), `Nodes() []string`.
2. **`wal.go` (`WAL`)** — `OpenWAL(path) (*WAL, []LogEntry, error)` (replays valid `u32BE len | payload | u32BE crc32` frames and truncates torn/corrupt tails), `Append(e LogEntry) error` (write + sync), `Entries() []LogEntry`, `TruncateTo(n int) error`, `Close() error`.
3. **`store.go` (`KVStore`)** — `NewKVStore()`, `Apply(e LogEntry) bool` (monotonic forward index; handles `OpPut`/`OpDelete` and updates `sessions[ClientID]` when `ClientID != ""`), `Get(key) (string, bool)`, `LastApplied() uint64`, `AppliedResult(clientID, seq) (uint64, bool)`, `Snapshot() Snapshot` (deep copy), `Restore(snap Snapshot)`.
4. **`cluster.go` (`Cluster`)** — `NewCluster(dir, numShards, replicas)`, `ShardForKey(key)`, `ShardCount()`, `Put(key, value)`, `PutIdempotent(clientID, seq, key, value)`, `Delete(key)`, `Get(key)` (leader-only linearizable read), `LeaderID(shard)`, `CrashNode(nodeID)`, `RestartNode(nodeID)`, `IsolateNode(nodeID, isolated)`, `TriggerElection(shard)` (elects most log-advanced alive, non-isolated survivor), `CommitIndex(nodeID)`, `NodeLog(nodeID)`, `SnapshotNode(nodeID)`.

Run the automated test suite:

```bash
./learn test 16-02
```

---

## 4. Further Reading

- Diego Ongaro & John Ousterhout, *In Search of an Understandable Consensus Algorithm (Raft)* (USENIX ATC 2014) — [papers/raft.md](../../../papers/raft.md)
- DeCandia et al., *Dynamo: Amazon's Highly Available Key-value Store* (SOSP 2007) — [papers/dynamo.md](../../../papers/dynamo.md)
- O'Neil et al., *The Log-Structured Merge-Tree (LSM-Tree)* — [papers/lsm-tree.md](../../../papers/lsm-tree.md)
- CockroachDB & TiKV Multi-Raft Architecture Docs — shard-level Raft groups, snapshot catch-up, and client idempotency tables.
