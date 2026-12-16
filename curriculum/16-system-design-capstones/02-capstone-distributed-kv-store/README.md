# Lesson 16-02: Capstone: Distributed Key-Value Store (WAL + LSM + Consistent Hashing + Raft)

**Track:** `16-system-design-capstones` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 150 min
**Prerequisite:** 05-03, 06-03, 06-05

> Reference: This capstone integrates 05-01/05-03 (WAL + storage), 06-03 (consistent hashing), and 06-05 (Raft) into one fault-tolerant cluster. The cluster is a deterministic in-process simulation of the production architecture — same invariants, no sockets.

---

## 1. Why This Matters

Single-node stores die with their host; single-leader stores bottleneck on one shard. Production systems (etcd, CockroachDB, TiKV) compose three mechanisms: **consistent hashing** maps keys to shards so load spreads and membership changes move few keys; each shard is a **Raft group** whose log replicates to a quorum before commit, giving linearizable reads/writes across leader failover; and every node's state machine is backed by a **write-ahead log** plus **snapshots**, so a crashed node replays to exactly the committed state. The hard part is never any piece alone — it is the seams: uncommitted entries a partitioned leader appended must never become visible, a restarted follower must truncate divergent log tails before rejoining, and a retried client write must apply exactly once. This capstone makes those seams explicit and testable.

---

## 2. Core Mental Model

### 2.1 Topology

```text
key --HashRing.Owner--> shard group --leader--> WAL append -> replicate -> quorum? -> commit+apply -> followers learn commit
                            |
              nodes shard-i-node-j (replicas=3), one leader per group
```

`ShardForKey` uses a virtual-node hash ring (`HashRing`, FNV-1a 32-bit tokens): each shard group registers tokens, a key resolves to the successor token's group. Writes go to the shard leader, which appends the entry at the next log index, syncs its WAL, replicates to followers (each follower persists the entry to *its* WAL before acking), and commits only with a quorum. On commit the leader applies to its state machine and propagates the commit index; followers apply then. Reads are served **only by the leader**, so a read always sees every committed write — linearizability.

### 2.2 WAL, snapshots, recovery

WAL records are length-prefixed with a CRC32 payload checksum; replay stops at the first torn/corrupt record and truncates the file there (05-01 discipline). `SnapshotNode` persists the state machine (KV map + applied client sessions + last index) as JSON via temp-file rename, then rewrites the WAL keeping only post-snapshot entries. Restart = load snapshot (if any) + replay WAL entries after it + resync from the current leader (truncate any divergent tail beyond the leader's log, append missing entries, adopt its commit index).

### 2.3 Failure model exercised by the tests

- **Crash:** `CrashNode` stops a node (WAL closed). Writes through a dead leader return `ErrNoLeader`; `TriggerElection` installs the most log-advanced survivor as leader in a new term.
- **Partition:** `IsolateNode(id, true)` cuts a node off replication. A partitioned leader can append locally but can never reach quorum, so its writes return `ErrUnavailable` and are **never applied**; the majority side elects a new leader and keeps committing. On heal + restart the minority node's divergent uncommitted tail is truncated.
- **Client retries:** `PutIdempotent(clientID, seq, k, v)` records `(clientID, seq) -> index` in the state machine when applied; a retry of an already-applied seq returns the original index without appending or re-applying.

**Edge cases:** replica count must be odd and ≥ 1; unknown node/shard ids return errors; `Get` on a shard with no live leader returns `ErrNoLeader`; snapshot of a dead node errors. All public methods are goroutine-safe (per-shard serialization).

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 16-02
```

Open `work/16-02/` (`ring.go`, `wal.go`, `store.go`, `cluster.go` — APIs below) and implement:

1. **Hash ring** — `NewHashRing(vnodesPerNode)`, `AddNode`, `RemoveNode`, `Owner(key) (string, bool)`, `PreferenceList(key, n) []string` (distinct nodes walking successors).
2. **WAL** — `OpenWAL(path)` replays and truncates torn tails; `Append(LogEntry)` (CRC-framed, synced), `Entries()`, `TruncateTo(n)`, `Close()`.
3. **State machine** — `KVStore.Apply(LogEntry) bool` (only forward indices), `Get`, `LastApplied`, `Snapshot()`/`Restore(Snapshot)` incl. client sessions (`AppliedResult(clientID, seq)`).
4. **Cluster** — `NewCluster(dir, numShards, replicas)`, `ShardForKey`, `Put`/`PutIdempotent`/`Delete`, leader-read `Get`, `CrashNode`/`RestartNode`/`IsolateNode`, `TriggerElection`, `LeaderID`, `CommitIndex`, `NodeLog`, `SnapshotNode`.

Run the automated test suite:

```bash
./learn test 16-02
```

---

## 4. Further Reading

- D. Ongaro & J. Ousterhout, "In Search of the Understandable Consensus Algorithm (Raft)" (2014) — leader election restriction and commit rules behind §2.3.
- etcd / CockroachDB architecture docs — multi-Raft sharding, snapshot catch-up, and WAL replay in production.
- R. J. Travis & et al., "Consistent hashing" (06-03) and 05-01 WAL lesson — the ring and durability layers reused here.
