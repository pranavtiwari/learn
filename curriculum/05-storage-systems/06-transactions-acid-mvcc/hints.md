# Hints for 05-06: Transactions, ACID & Snapshot Isolation (MVCC)

## Level 1 — Snapshots and Version Chains

Think in timestamps, not locks. `Begin` freezes `snapshot = store.nextTS`; a read returns the newest chain entry with `CommitTS <= snapshot`. Keep chains sorted by appending at commit time — commits are serialized by the store mutex, so appends naturally arrive in `CommitTS` order and the *last* entry is always the newest. Buffered writes live only in the transaction's own map, which is why uncommitted and aborted writes are automatically invisible.

## Level 2 — Commit-Time Checks

Order matters inside `Commit` (all under `store.mu`): finished? read-only violation? empty write set (succeed, no timestamp advance)? then first-committer-wins — for each written key, if the chain's last `CommitTS > snapshot`, abort with `ErrConflict` and apply nothing. Only after that, for Serializable, build the SSI candidate graph: outgoing edges `self -> committedWriter` for read keys overwritten after your snapshot, inbound edges `committedReader -> self` for keys you write. Detect a cycle *through self* on a copy; persist graph copy plus `txnInfo` only on success.

### Pitfalls
- Copy value bytes on `Put`, `Get`, and `Scan` — callers must not alias store memory.
- Record a key in the read set on snapshot reads (`Get` miss *and* hit), but not when the value came from your own buffer.
- `Scan` should record the snapshot keys under the prefix it surfaces, then overlay own writes/deletes, then sort.

## Level 3 — SSI Cycle Detection and GC

```text
addEdge(graph, from, to): graph[from][to] = true; ensure graph[to] exists
cycleThrough(graph, self): DFS/BFS from self following outgoing edges;
                           if you can reach self again -> cycle
write-skew check: T2 -> T1 (T2 read "a", T1 wrote it) and T1 -> T2 (T1 read
"b", T2 writes it) forms a 2-cycle through T2 -> ErrSerializationFailure
```

For `CollectGarbage(watermark)`, scan each chain from the newest end to find the *last* index with `CommitTS <= watermark`; keep `chain[idx:]` and drop everything before it. If that index is 0 there is nothing older to drop. A tombstone kept this way still correctly reads as "absent".
