# Lesson 15-05: Local-First Sync Engine: Offline Mutation Queue, Causal Sync & Sequence CRDTs (RGA)

**Track:** `15-frontend-crdts` | **Difficulty:** L4 (Staff / Principal) | **Language:** Python | **Est. Time:** 105 min

> Reference: Extends 15-01 (state-based CRDTs) into operation-based, local-first sync; see [CRDT Papers](../../../papers/) for RGA/Logoot lineage.

---

## 1. Why This Matters

Local-first apps must let users type offline, show their edits instantly (optimistically, no server round-trip, no UI jumps when the ack finally arrives), and still converge byte-identically once everyone syncs — even when two people type at the same position at the same time. Naive index-based merges interleave concurrent runs (`ABAB` instead of `AABB`) and resurrect deleted text when messages arrive out of order.

The **RGA (Replicated Growable Array)** solves ordering with unique `(lamport, site)` character IDs anchored to a parent character: concurrent inserts at the same spot become *siblings* ordered deterministically, so every replica that has seen the same ops computes the same text regardless of arrival order. An **offline mutation queue** ordered by Lamport clock pushes causally-ordered ops on reconnect, and **horizon-based compaction** reclaims tombstones once every peer is known to have passed them.

---

## 2. Core Mental Model

### 2.1 RGA tree

```text
CharID = (lamport, site)        ROOT = (0, "")
parent of a new char = visible char at index-1 (ROOT if index == 0)
children of a parent: ordered by DESCENDING (lamport, site)
text = pre-order DFS (node, then children), skipping tombstones

   ROOT ── (5,bob)'B' ── (6,bob)'2' ...        concurrent inserts at the
        └─ (5,alice)'A' ── (6,alice)'1'        same parent are siblings
```

Because sibling order depends only on IDs — never on arrival order — applying the same op set in *any* permutation converges. Inserts whose parent is missing and deletes whose target is missing are **buffered** and flushed as soon as the dependency lands. Duplicate ops (by `op_id`) are idempotent no-ops returning `False`.

### 2.2 Ops

```text
insert: {"kind":"insert","op_id":id,"id":id,"char":c,"parent":parent_id}
delete: {"kind":"delete","op_id":delete_id,"target":node_id}
```

Local `insert`/`delete` tick the Lamport clock (`max_seen + 1`), apply optimistically, and (for `SyncClient`) enqueue the op. `apply_operation` updates the clock from any remote `op_id`.

### 2.3 Offline queue, client & server

`OfflineQueue.pending()` returns unacked mutations in causal order `(lamport, seq)` — a child insert (its parent is an earlier visible char, hence earlier lamport from the same site) always precedes its parent's successors as observed locally. `SyncClient.sync(server)` pushes pending ops in that order, acks them out of the queue, then pulls unseen server-log ops (its own echoed ops are skipped — no UI jump). The server is a sequencing log with its own RGA; `converge(clients, server)` rounds until a full round moves nothing.

### 2.4 Compaction

`compact(horizon)` where `horizon[site]` = greatest lamport *every peer* has seen from that site. Only **leaf tombstones** at/below the horizon are pruned: internal tombstones anchor children and must stay. Removed IDs are remembered (`_compacted`) so late duplicate inserts/deletes are ignored rather than resurrecting text. Text is unchanged by compaction, and a compacted replica still converges with uncompacted peers.

Edge cases: non-single-char inserts (`ValueError`), out-of-range visible indices (`IndexError`), duplicate pending queue entries (`ValueError`), and unknown `ops_since` cursors (`IndexError`).

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 15-05
```

Open `work/15-05/localfirst.py` and implement:

1. **`RGA(site)`:** `text()`, `__len__`, `visible_ids()`, `node_count()`, `tombstone_count()`, `clock` property; `insert(index, char) -> CharID`, `delete(index) -> CharID`; `apply_operation(op) -> bool`, `apply_insert(node_id, char, parent) -> bool`, `apply_delete(target, op_id=None) -> bool`; `export_operations()`, `merge(other)`, `fork(site)`, `compact(horizon) -> int` per §2.
2. **`OfflineQueue`:** `enqueue(op, site) -> Mutation`, `pending()`, `ack_op_ids(op_ids) -> int`, `ack_up_to(seq) -> int`, `__len__`. `Mutation(seq, lamport, site, op, acked=False)` dataclass.
3. **`SyncServer(site="server")`:** `receive(ops) -> list[op_id]` (acks every op, logs new ones), `ops_since(index)`, `__len__`, `text()`, public `rga`.
4. **`SyncClient(site)`:** public `rga`/`queue`, `text()`, `pending_count`, `local_insert(index, char) -> CharID`, `local_delete(index) -> CharID`, `sync(server) -> {"pushed", "pulled", "remaining"}`, plus module helper `converge(clients, server, rounds=4)`.

Run the automated test suite:

```bash
./learn test 15-05
```

---

## 4. Further Reading

- Roh et al., *"Replicated abstract data types: Building blocks for collaborative applications"* (J. Parallel Distrib. Comput. '11) — RGA.
- Kleppmann et al., *"Local-first software"* (Ink & Switch '19) — optimistic local edits and causal sync.
- Shapiro et al., *"Conflict-free replicated data types"* (SSS '11) — convergence foundations from 15-01.
- Lamport, *"Time, Clocks, and the Ordering of Events"* (CACM '78) — the clock used for IDs and queue order.
