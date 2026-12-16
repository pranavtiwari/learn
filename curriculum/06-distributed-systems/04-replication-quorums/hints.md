# Hints for 06-04: Replication & Dynamo Quorums

## Level 1 — Deterministic Preference List & Monotonic Versioning
Hash each key with FNV-1a (`fnv.New64a()`) to pick a starting index `start := int(h % uint64(len(nodes)))`, and take the `N` nodes `(start + i) % len(nodes)` (sorted `Nodes` or configured order—consistent preference order per key!).
In a simulated single-cluster coordinator, track a cluster-wide monotonic counter `nextVersion int64` (or `maxObserved + 1`) so every `Put` receives a strictly increasing `Version`.

## Level 2 — Read Repair & Sloppy Quorum Hints
In `Get(key)`:
- Query all **healthy** nodes in the preference list (must have `>= R` healthy responders; otherwise return `ErrQuorumUnavailable`).
- Track the maximum `Version` seen across those responses, plus which healthy responders either didn't have the key or had `v.Version < best.Version`.
- Write `best` directly to those stale/missing healthy responders (read repair!).
In `Put(key, val)` when `SloppyQuorum == true`:
- For each missing preference node `owner`, walk clockwise from `(start + N) % len(Nodes)` to pick the next healthy non-preference node and store `{targetNode: owner, key: key, val: vv}` in its hint buffer.

## Level 3 — Merkle-Tree Bucket Anti-Entropy
Divide the keyspace into `B = 16` deterministic buckets (`bucket = fnvHash(key) % 16`).
- When syncing `(nodeA, nodeB)`, include only keys whose preference list contains **both** `nodeA` and `nodeB`. Hash the length-framed sorted `(key, version, value)` entries in each leaf bucket, then hash pairs upward into a 4-level binary Merkle tree.
- In `AntiEntropySync(nodeA, nodeB)`:
  1. Compare root hashes—if equal, return `0` immediately!
  2. Recurse down only differing subtrees to find differing leaf buckets.
  3. For shared keys in differing buckets, take the higher `Version` across `nodeA` and `nodeB` and update the lagging node!
