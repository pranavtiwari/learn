# Hints for 16-02: Capstone: Distributed Key-Value Store (WAL + LSM + Consistent Hashing + Raft)

## Level 1 — Quorum Before Visible, WAL Before Ack

Every write follows the same pipeline: leader appends at `lastIndex+1` and fsyncs its WAL, replicates the entry to followers (each fsyncs before acking), and only when leader + acks reach `(replicas/2)+1` does commitIndex advance and anyone apply. Reads come from the leader only — that is the entire linearizability argument in this simulation. The ring is 06-03 verbatim: FNV tokens per virtual node, successor lookup with wraparound, preference lists by walking successors and skipping duplicates. WAL records are `u32BE len | payload | u32BE crc32(payload)`; replay stops at the first short or bad-checksum record and truncates the file to that offset.

### Node state to keep

`log []LogEntry` (by Index, may start after a snapshot), `commitIndex`, `term`, `alive`, `partitioned`, `snapshotIndex`, plus one `KVStore` and one open `*WAL` per node. The cluster keeps one mutex per shard and serializes writes through it.

## Level 2 — Election, Partition, and Resync Rules

Election picks, among alive non-partitioned voters, the candidate with the highest `(lastLogTerm, lastIndex)` — the Raft restriction that a committed entry survives because it sits on a quorum. The winner's term becomes `maxTerm+1`. A partitioned node's entries never commit: its leader attempts ack-count `1 < quorum` and returns `ErrUnavailable`, leaving the entry in logs but unapplied. Resync on restart is: load snapshot into the store, replay WAL entries after it, then copy the leader's log — truncate follower entries beyond the leader's last index, append what's missing (skipping indices already covered by the snapshot), adopt the leader's commitIndex, and apply up to it. Truncation must rewrite the WAL file, not just trim the slice.

### Idempotency plumbing

Store `sessions[clientID] = {seq, index}` inside `KVStore` when an entry with `ClientID != ""` applies. `PutIdempotent` checks `AppliedResult(client, seq)` *before* appending — if `seq <= appliedSeq` it returns the recorded index immediately. Because sessions live in the replicated state machine, followers learn them via the log.

## Level 3 — Core Write Path Skeleton

```go
func (s *shardGroup) replicateAndCommit(e LogEntry) (uint64, error) {
    leader := s.nodes[s.leader]
    if !leader.alive { return 0, ErrNoLeader }
    e.Index = leader.lastIndex() + 1
    e.Term = leader.term
    leader.appendLocal(e)            // WAL sync + log append, no apply yet
    acks, synced := 1, []*node{}
    for _, f := range s.nodes {
        if f == leader || !f.alive || f.partitioned || leader.partitioned { continue }
        f.syncFrom(leader, e.Index)  // truncate/append by Index, WAL first
        acks++; synced = append(synced, f)
    }
    if acks < s.quorum() { return e.Index, ErrUnavailable } // stays uncommitted
    leader.commitIndex = e.Index
    leader.applyUpToCommit()
    for _, f := range synced {
        f.commitIndex = min(e.Index, f.lastIndex())
        f.applyUpToCommit()          // followers apply only after commit
    }
    return e.Index, nil
}
```

Pitfall: apply strictly in index order and only up to `commitIndex`. Applying on append (before quorum) is how partitioned writes leak into reads — the tests isolate a leader precisely to catch that.
