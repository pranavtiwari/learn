"""Lesson 15-05: Local-First Sync — Offline Queue, Causal Sync & RGA (solution)."""

from __future__ import annotations

from dataclasses import dataclass, field

# A character / operation ID: (lamport, site). Root sentinel is (0, "").
CharID = tuple[int, str]
ROOT: CharID = (0, "")


def _norm_id(value) -> CharID:
    lamport, site = value
    return (int(lamport), str(site))


@dataclass
class _Node:
    node_id: CharID
    char: str
    parent: CharID
    deleted: bool = False
    delete_op_id: CharID | None = None


class RGA:
    """Replicated Growable Array sequence CRDT.

    Characters form a tree under ROOT. Children of a parent are ordered by
    descending (lamport, site); text is a pre-order DFS skipping tombstones.
    Remote inserts whose parent is not yet known (and deletes whose target
    is not yet known) are buffered and flushed causally, so applying the
    same op set in any order converges to identical text.
    """

    def __init__(self, site: str) -> None:
        if not site:
            raise ValueError("site must be non-empty")
        self.site = site
        self._clock = 0
        self._nodes: dict[CharID, _Node] = {ROOT: _Node(ROOT, "", ROOT)}
        self._children: dict[CharID, list[CharID]] = {ROOT: []}
        self._seen_ops: set[CharID] = set()
        self._op_log: list[dict] = []
        self._pending_inserts: dict[CharID, dict] = {}
        self._pending_deletes: list[dict] = []
        self._compacted: set[CharID] = set()

    @property
    def clock(self) -> int:
        return self._clock

    def _dfs_ids(self) -> list[CharID]:
        out: list[CharID] = []
        stack = list(reversed(self._children.get(ROOT, [])))
        # Iterative pre-order: node, then its children (descending id order
        # is preserved because children lists are kept sorted descending).
        while stack:
            nid = stack.pop()
            out.append(nid)
            kids = self._children.get(nid, [])
            for k in reversed(kids):
                stack.append(k)
        return out

    def text(self) -> str:
        return "".join(self._nodes[i].char for i in self._dfs_ids() if not self._nodes[i].deleted)

    def __len__(self) -> int:
        return len(self.visible_ids())

    def visible_ids(self) -> list[CharID]:
        return [i for i in self._dfs_ids() if not self._nodes[i].deleted]

    def node_count(self) -> int:
        return len(self._nodes) - 1  # exclude ROOT

    def tombstone_count(self) -> int:
        return sum(1 for i, n in self._nodes.items() if i != ROOT and n.deleted)

    def insert(self, index: int, char: str) -> CharID:
        """Local insert at a visible index. Returns the new CharID."""
        if not isinstance(char, str) or len(char) != 1:
            raise ValueError("char must be a single character")
        vis = self.visible_ids()
        if index < 0 or index > len(vis):
            raise IndexError("insert index out of range")
        parent = vis[index - 1] if index > 0 else ROOT
        lamport = self._clock + 1
        node_id: CharID = (lamport, self.site)
        op = {"kind": "insert", "op_id": node_id, "id": node_id, "char": char, "parent": parent}
        self.apply_operation(op)
        return node_id

    def delete(self, index: int) -> CharID:
        """Local delete of the visible char at index. Returns its CharID."""
        vis = self.visible_ids()
        if index < 0 or index >= len(vis):
            raise IndexError("delete index out of range")
        target = vis[index]
        lamport = self._clock + 1
        op_id: CharID = (lamport, self.site)
        self.apply_operation({"kind": "delete", "op_id": op_id, "target": target})
        return target

    def _insert_node(self, node_id, char, parent) -> None:
        self._nodes[node_id] = _Node(node_id, char, parent)
        self._children.setdefault(node_id, [])
        sibs = self._children.setdefault(parent, [])
        # Keep siblings sorted by descending (lamport, site).
        pos = 0
        while pos < len(sibs) and sibs[pos] > node_id:
            pos += 1
        sibs.insert(pos, node_id)
        if node_id[0] > self._clock:
            self._clock = node_id[0]

    def _flush_pending(self) -> None:
        progress = True
        while progress:
            progress = False
            for nid in list(self._pending_inserts):
                op = self._pending_inserts[nid]
                if op["parent"] in self._nodes:
                    del self._pending_inserts[nid]
                    self._insert_node(nid, op["char"], op["parent"])
                    progress = True
            for op in list(self._pending_deletes):
                if op["target"] in self._nodes:
                    self._pending_deletes.remove(op)
                    node = self._nodes[op["target"]]
                    node.deleted = True
                    node.delete_op_id = op["op_id"]
                    progress = True

    def apply_operation(self, op: dict) -> bool:
        """Apply {"kind": "insert"/"delete", ...}. False if duplicate."""
        if not isinstance(op, dict) or "kind" not in op or "op_id" not in op:
            raise ValueError("op must be a dict with kind and op_id")
        kind = op["kind"]
        op_id = _norm_id(op["op_id"])
        if op_id in self._seen_ops:
            return False
        if op_id[0] > self._clock:
            self._clock = op_id[0]
        if kind == "insert":
            node_id = _norm_id(op.get("id", op_id))
            char = op["char"]
            if not isinstance(char, str) or len(char) != 1:
                raise ValueError("insert char must be a single character")
            parent_raw = op.get("parent", ROOT)
            parent = ROOT if parent_raw is None else _norm_id(parent_raw)
            norm = {"kind": "insert", "op_id": op_id, "id": node_id, "char": char, "parent": parent}
            self._seen_ops.add(op_id)
            self._op_log.append(norm)
            if node_id in self._compacted:
                return True
            if node_id in self._nodes:
                return True
            if parent not in self._nodes:
                self._pending_inserts[node_id] = norm
                return True
            self._insert_node(node_id, char, parent)
            self._flush_pending()
            # A delete may have been buffered ahead of this insert.
            self._flush_pending()
            return True
        if kind == "delete":
            target = _norm_id(op["target"])
            norm = {"kind": "delete", "op_id": op_id, "target": target}
            self._seen_ops.add(op_id)
            self._op_log.append(norm)
            if target in self._compacted:
                return True
            if target not in self._nodes:
                self._pending_deletes.append(norm)
                return True
            node = self._nodes[target]
            node.deleted = True
            node.delete_op_id = op_id
            return True
        raise ValueError(f"unknown op kind {kind!r}")

    def apply_insert(self, node_id, char: str, parent) -> bool:
        nid = _norm_id(node_id)
        par = ROOT if parent is None else _norm_id(parent)
        return self.apply_operation({"kind": "insert", "op_id": nid, "id": nid, "char": char, "parent": par})

    def apply_delete(self, target, op_id=None) -> bool:
        tgt = _norm_id(target)
        oid = _norm_id(op_id) if op_id is not None else (self._clock + 1, self.site)
        return self.apply_operation({"kind": "delete", "op_id": oid, "target": tgt})

    def export_operations(self) -> list[dict]:
        return [dict(op) for op in self._op_log]

    def merge(self, other: RGA) -> None:
        for op in other.export_operations():
            self.apply_operation(dict(op))

    def fork(self, site: str) -> RGA:
        clone = RGA(site)
        clone.merge(self)
        return clone

    def compact(self, horizon: dict[str, int]) -> int:
        """Prune leaf tombstones at/below the per-site stability horizon.

        horizon[site] = max lamport every peer is known to have seen from
        that site. Only deleted leaves are removed (internal tombstones
        anchor children, so they stay). Returns number removed. Text and
        convergence under later ops are preserved; late ops for a compacted
        id are remembered and ignored instead of resurrecting it.
        """
        removed = 0
        progress = True
        while progress:
            progress = False
            for nid, node in list(self._nodes.items()):
                if nid == ROOT or not node.deleted:
                    continue
                if self._children.get(nid):
                    continue  # internal tombstone anchors children
                if horizon.get(node.node_id[1], 0) < node.node_id[0]:
                    continue
                parent = node.parent
                sibs = self._children.get(parent, [])
                if nid in sibs:
                    sibs.remove(nid)
                del self._nodes[nid]
                self._children.pop(nid, None)
                self._compacted.add(nid)
                removed += 1
                progress = True
        return removed


@dataclass
class Mutation:
    seq: int
    lamport: int
    site: str
    op: dict
    acked: bool = False


class OfflineQueue:
    """FIFO-by-(lamport, seq) mutation queue for unacknowledged ops."""

    def __init__(self) -> None:
        self._mutations: list[Mutation] = []
        self._next_seq = 1

    def enqueue(self, op: dict, site: str) -> Mutation:
        if not isinstance(op, dict) or "op_id" not in op:
            raise ValueError("op must be a dict with op_id")
        oid = _norm_id(op["op_id"])
        for m in self._mutations:
            if _norm_id(m.op["op_id"]) == oid and not m.acked:
                raise ValueError("duplicate pending mutation")
        lamport = int(op["op_id"][0]) if isinstance(op["op_id"], (list, tuple)) else 0
        # Lamport may also be carried explicitly.
        lamport = int(op.get("lamport", lamport))
        mut = Mutation(seq=self._next_seq, lamport=lamport, site=site, op=dict(op))
        self._next_seq += 1
        self._mutations.append(mut)
        return mut

    def pending(self) -> list[Mutation]:
        """Unacked mutations in causal order: (lamport, seq) ascending."""
        return sorted((m for m in self._mutations if not m.acked), key=lambda m: (m.lamport, m.seq))

    def ack_op_ids(self, op_ids) -> int:
        ids = {_norm_id(i) for i in op_ids}
        before = len(self._mutations)
        self._mutations = [m for m in self._mutations if _norm_id(m.op["op_id"]) not in ids]
        return before - len(self._mutations)

    def ack_up_to(self, seq: int) -> int:
        before = len(self._mutations)
        self._mutations = [m for m in self._mutations if m.seq > seq]
        return before - len(self._mutations)

    def __len__(self) -> int:
        return sum(1 for m in self._mutations if not m.acked)


class SyncServer:
    """Sequencing log + its own RGA replica. Acknowledges every received op."""

    def __init__(self, site: str = "server") -> None:
        self.site = site
        self.rga = RGA(site)
        self._log: list[dict] = []
        self._seen: set[CharID] = set()

    def receive(self, ops: list[dict]) -> list[CharID]:
        """Append new ops to the log, apply to server RGA, ack their op_ids."""
        acked: list[CharID] = []
        for op in ops:
            if not isinstance(op, dict) or "op_id" not in op:
                raise ValueError("op must be a dict with op_id")
            oid = _norm_id(op["op_id"])
            acked.append(oid)
            if oid in self._seen:
                continue
            self._seen.add(oid)
            stored = dict(op)
            self._log.append(stored)
            self.rga.apply_operation(dict(stored))
        return acked

    def ops_since(self, index: int) -> list[dict]:
        if index < 0 or index > len(self._log):
            raise IndexError("ops_since index out of range")
        return [dict(op) for op in self._log[index:]]

    def __len__(self) -> int:
        return len(self._log)

    def text(self) -> str:
        return self.rga.text()


class SyncClient:
    """Local-first client: optimistic local ops queued until server ack."""

    def __init__(self, site: str) -> None:
        self.site = site
        self.rga = RGA(site)
        self.queue = OfflineQueue()
        self._cursor = 0
        self._seen_ops: set[CharID] = set()

    def text(self) -> str:
        return self.rga.text()

    @property
    def pending_count(self) -> int:
        return len(self.queue)

    def local_insert(self, index: int, char: str) -> CharID:
        if not isinstance(char, str) or len(char) != 1:
            raise ValueError("char must be a single character")
        vis = self.rga.visible_ids()
        if index < 0 or index > len(vis):
            raise IndexError("insert index out of range")
        parent = vis[index - 1] if index > 0 else ROOT
        lamport = self.rga.clock + 1
        node_id: CharID = (lamport, self.site)
        op = {"kind": "insert", "op_id": node_id, "id": node_id, "char": char, "parent": parent, "lamport": lamport}
        self.rga.apply_operation(op)
        self._seen_ops.add(node_id)
        self.queue.enqueue(op, self.site)
        return node_id

    def local_delete(self, index: int) -> CharID:
        vis = self.rga.visible_ids()
        if index < 0 or index >= len(vis):
            raise IndexError("delete index out of range")
        target = vis[index]
        lamport = self.rga.clock + 1
        op_id: CharID = (lamport, self.site)
        op = {"kind": "delete", "op_id": op_id, "target": target, "lamport": lamport}
        self.rga.apply_operation(op)
        self._seen_ops.add(op_id)
        self.queue.enqueue(op, self.site)
        return target

    def sync(self, server: SyncServer) -> dict:
        """Push pending (causal order), ack, then pull unseen server ops.

        Returns {"pushed": int, "pulled": int, "remaining": int}.
        """
        pending = self.queue.pending()
        ops = [dict(m.op) for m in pending]
        acked = server.receive(ops) if ops else []
        self.queue.ack_op_ids(acked)
        new_ops = server.ops_since(self._cursor)
        self._cursor += len(new_ops)
        pulled = 0
        for op in new_ops:
            oid = _norm_id(op["op_id"])
            if oid in self._seen_ops:
                continue
            self._seen_ops.add(oid)
            self.rga.apply_operation(op)
            pulled += 1
        return {"pushed": len(acked), "pulled": pulled, "remaining": len(self.queue)}


def converge(clients: list[SyncClient], server: SyncServer, rounds: int = 4) -> None:
    """Repeatedly sync every client until a full round moves nothing new."""
    for _ in range(rounds):
        moved = 0
        for c in clients:
            r = c.sync(server)
            moved += r["pushed"] + r["pulled"]
        if moved == 0:
            return
