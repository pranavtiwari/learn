"""Lesson 15-05: Local-First Sync — Offline Queue, Causal Sync & RGA (starter)."""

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

    def text(self) -> str:
        raise NotImplementedError("TODO: implement RGA.text")

    def __len__(self) -> int:
        raise NotImplementedError("TODO: implement RGA.__len__")

    def visible_ids(self) -> list[CharID]:
        raise NotImplementedError("TODO: implement RGA.visible_ids")

    def node_count(self) -> int:
        raise NotImplementedError("TODO: implement RGA.node_count")

    def tombstone_count(self) -> int:
        raise NotImplementedError("TODO: implement RGA.tombstone_count")

    def insert(self, index: int, char: str) -> CharID:
        """Local insert at a visible index. Returns the new CharID."""
        raise NotImplementedError("TODO: implement RGA.insert")

    def delete(self, index: int) -> CharID:
        """Local delete of the visible char at index. Returns its CharID."""
        raise NotImplementedError("TODO: implement RGA.delete")

    def apply_operation(self, op: dict) -> bool:
        """Apply {"kind": "insert"/"delete", ...}. False if duplicate."""
        raise NotImplementedError("TODO: implement RGA.apply_operation")

    def apply_insert(self, node_id, char: str, parent) -> bool:
        raise NotImplementedError("TODO: implement RGA.apply_insert")

    def apply_delete(self, target, op_id=None) -> bool:
        raise NotImplementedError("TODO: implement RGA.apply_delete")

    def export_operations(self) -> list[dict]:
        raise NotImplementedError("TODO: implement RGA.export_operations")

    def merge(self, other: RGA) -> None:
        raise NotImplementedError("TODO: implement RGA.merge")

    def fork(self, site: str) -> RGA:
        raise NotImplementedError("TODO: implement RGA.fork")

    def compact(self, horizon: dict[str, int]) -> int:
        """Prune leaf tombstones at/below the per-site stability horizon.

        horizon[site] = max lamport every peer is known to have seen from
        that site. Only deleted leaves are removed (internal tombstones
        anchor children, so they stay). Returns number removed. Text and
        convergence under later ops are preserved; late ops for a compacted
        id are remembered and ignored instead of resurrecting it.
        """
        raise NotImplementedError("TODO: implement RGA.compact")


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
        raise NotImplementedError("TODO: implement OfflineQueue.enqueue")

    def pending(self) -> list[Mutation]:
        """Unacked mutations in causal order: (lamport, seq) ascending."""
        raise NotImplementedError("TODO: implement OfflineQueue.pending")

    def ack_op_ids(self, op_ids) -> int:
        """Remove acked mutations. Returns number removed."""
        raise NotImplementedError("TODO: implement OfflineQueue.ack_op_ids")

    def ack_up_to(self, seq: int) -> int:
        raise NotImplementedError("TODO: implement OfflineQueue.ack_up_to")

    def __len__(self) -> int:
        raise NotImplementedError("TODO: implement OfflineQueue.__len__")


class SyncServer:
    """Sequencing log + its own RGA replica. Acknowledges every received op."""

    def __init__(self, site: str = "server") -> None:
        self.site = site
        self.rga = RGA(site)
        self._log: list[dict] = []
        self._seen: set[CharID] = set()

    def receive(self, ops: list[dict]) -> list[CharID]:
        """Append new ops to the log, apply to server RGA, ack their op_ids."""
        raise NotImplementedError("TODO: implement SyncServer.receive")

    def ops_since(self, index: int) -> list[dict]:
        raise NotImplementedError("TODO: implement SyncServer.ops_since")

    def __len__(self) -> int:
        raise NotImplementedError("TODO: implement SyncServer.__len__")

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
        raise NotImplementedError("TODO: implement SyncClient.local_insert")

    def local_delete(self, index: int) -> CharID:
        raise NotImplementedError("TODO: implement SyncClient.local_delete")

    def sync(self, server: SyncServer) -> dict:
        """Push pending (causal order), ack, then pull unseen server ops.

        Returns {"pushed": int, "pulled": int, "remaining": int}.
        """
        raise NotImplementedError("TODO: implement SyncClient.sync")


def converge(clients: list[SyncClient], server: SyncServer, rounds: int = 4) -> None:
    """Repeatedly sync every client until a full round moves nothing new."""
    for _ in range(rounds):
        moved = 0
        for c in clients:
            r = c.sync(server)
            moved += r["pushed"] + r["pulled"]
        if moved == 0:
            return
