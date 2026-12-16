# Hints for 15-05: Local-First Sync Engine: Offline Mutation Queue, Causal Sync & Sequence CRDTs (RGA)

## Level 1 — Mental Model: IDs and parents, not positions

Positions are local and unstable — two users inserting "at index 5" mean different things. RGA instead names each character once with `(lamport, site)` and anchors it to the character that was visibly before it (`parent`, or `ROOT` at index 0). Text is recomputed from the tree: pre-order DFS where siblings are ordered by *descending* `(lamport, site)`. Arrival order never appears in the output, which is exactly why permutations converge and concurrent runs stay contiguous instead of interleaving.

### Sub-check

If your merge logic ever compares *indices* between replicas, it is wrong — compare IDs and walk parents.

## Level 2 — Algorithm: buffering, queue order, compaction horizon

Delivery is not causal: a child insert can arrive before its parent, a delete before its target insert. Buffer both (`pending` inserts keyed by node id, pending deletes list) and flush repeatedly after each successful insert until no progress. Dedup by `op_id` first (duplicates return `False`); every op — local or remote — advances the clock to `max(clock, op_id.lamport)`. The offline queue emits pending mutations sorted by `(lamport, seq)`, which guarantees a client's ops reach the server in causal order. Compaction removes only tombstones that are *leaves* (no children anchor to them) **and** whose `(site, lamport)` is at/below `horizon[site]`; remember removed ids so late duplicates cannot resurrect them.

### Invariants

`text()` skips tombstones but DFS still descends through them; `visible_ids()` is the DFS order minus tombstones; local insert/delete indices always refer to *visible* positions.

## Level 3 — Concrete pitfalls: sibling order and echo suppression

Siblings must be sorted descending by the **full `(lamport, site)` tuple** — sorting by lamport alone makes two sites' same-lamport inserts order-dependent. Insert the new node into the parent's child list by scanning for the first sibling smaller than it. For sync: after pushing, the client pulls its *own* ops back from the server log — suppress echoes via a seen-op set, or counts/text will double-apply (RGA dedup saves the text, but your `pulled` counts lie). Finally, a delete op's `op_id` is *not* its target id: two sites deleting the same char concurrently produce two distinct delete ops targeting one node — both must be accepted, and the tombstone applied once.
