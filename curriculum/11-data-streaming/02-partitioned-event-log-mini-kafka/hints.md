# Hints for 11-02: Partitioned Event Log & Consumer Groups

## Level 1 — Layout on Disk

One directory per topic holding `p<partition>/` subdirectories, each with segment files (`000000.log`, `000001.log`, ...). Store topic partition count in a small `meta.json` and consumer-group state in one `groups.json` rewritten atomically (temp file + rename) on every join/leave/commit. Frame each record as length + CRC32 + payload so recovery can stop cleanly at a torn tail.

## Level 2 — Routing, Segments, Rebalance

Keyed records: FNV-1a hash of the key modulo partition count. Empty key: per-topic round-robin counter. Roll to a new segment when current size + new frame would exceed `segmentMaxBytes` (a single oversized frame still lands in a fresh segment). Rebalance: sort member names, assign partition `p` to `members[p % n]`; new owners start fetching at the group's committed offset, continuing owners keep their fetch position.

## Level 3 — Pitfalls

`CommitOffset` stores the *next* offset to consume, and must reject offsets beyond `EndOffset`. `Poll` must not commit — if a member leaves before committing, the new owner must redeliver from the last committed offset (at-least-once). On `NewBroker`, rebuild per-partition end offsets by counting frames across segments and restore fetch positions from committed offsets. Guard all state with one mutex; sync each append so reopen-without-close recovers it.
