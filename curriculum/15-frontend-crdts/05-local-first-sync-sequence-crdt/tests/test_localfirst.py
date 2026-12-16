"""Tests for Lesson 15-05: RGA convergence, offline queue, compaction."""

from __future__ import annotations

import random
import unittest

from localfirst import (
    ROOT,
    OfflineQueue,
    RGA,
    SyncClient,
    SyncServer,
    converge,
)


def build_concurrent(seed: int = 0):
    """Two sites fork a common base, edit concurrently, return (a, b, ops)."""
    base = RGA("base")
    for ch in "hello":
        base.insert(len(base), ch)
    a = base.fork("alice")
    b = base.fork("bob")
    # Concurrent inserts at the same position (interleaving-prone).
    a.insert(5, "A")
    a.insert(6, "1")
    b.insert(5, "B")
    b.insert(5, "2")  # bob types "2B" locally at the tail
    a.delete(0)  # alice deletes 'h'
    b.delete(4)  # bob deletes 'o'
    ops = a.export_operations() + [op for op in b.export_operations() if op not in a.export_operations()]
    return a, b, ops


class TestRGABasics(unittest.TestCase):
    def test_insert_delete_text_and_bounds(self):
        r = RGA("s1")
        r.insert(0, "a")
        r.insert(1, "c")
        r.insert(1, "b")
        self.assertEqual(r.text(), "abc")
        self.assertEqual(len(r), 3)
        removed = r.delete(1)
        self.assertEqual(r.text(), "ac")
        self.assertEqual(r.tombstone_count(), 1)
        # Visible index now skips the tombstone.
        r.insert(1, "b")
        self.assertEqual(r.text(), "abc")
        with self.assertRaises(IndexError):
            r.insert(99, "x")
        with self.assertRaises(IndexError):
            r.delete(99)
        with self.assertRaises(ValueError):
            r.insert(0, "xy")
        with self.assertRaises(ValueError):
            r.insert(0, "")
        _ = removed

    def test_lamport_ids_unique_and_monotone(self):
        r = RGA("s1")
        i1 = r.insert(0, "a")
        i2 = r.insert(1, "b")
        self.assertLess(i1[0], i2[0])
        self.assertEqual(i1[1], "s1")
        self.assertEqual(i2[1], "s1")


class TestRGAConvergence(unittest.TestCase):
    def test_concurrent_replicas_converge_after_merge(self):
        a, b, _ = build_concurrent()
        a.merge(b)
        b.merge(a)
        self.assertEqual(a.text(), b.text())
        # Both deletes applied, both concurrent inserts present.
        for ch in "elAB12":
            self.assertIn(ch, a.text())
        self.assertNotIn("h", a.text())
        self.assertEqual(a.text().count("o"), 0)

    def test_convergence_under_all_shuffled_permutations(self):
        a, b, ops = build_concurrent()
        # Dedupe by op_id.
        seen = {}
        for op in ops:
            seen[op["op_id"]] = op
        uniq = list(seen.values())
        expected = None
        rng = random.Random(42)
        for trial in range(25):
            shuffled = list(uniq)
            rng.shuffle(shuffled)
            fresh = RGA("fresh")
            for op in shuffled:
                fresh.apply_operation(dict(op))
            if expected is None:
                expected = fresh.text()
                a.merge(b)
                self.assertEqual(expected, a.text())
            self.assertEqual(fresh.text(), expected, f"trial {trial} diverged")
            self.assertEqual(fresh.tombstone_count(), 2)

    def test_idempotent_reapplication(self):
        _, _, ops = build_concurrent()
        r = RGA("fresh")
        for op in ops:
            r.apply_operation(dict(op))
        once = (r.text(), r.node_count(), r.tombstone_count())
        for op in ops:
            self.assertFalse(r.apply_operation(dict(op)))
        self.assertEqual((r.text(), r.node_count(), r.tombstone_count()), once)

    def test_out_of_order_causal_buffering(self):
        src = RGA("s")
        ids = [src.insert(i, ch) for i, ch in enumerate("cat")]
        ops = src.export_operations()
        # Apply child before parent, delete before insert.
        r = RGA("dst")
        r.apply_operation(dict(ops[2]))  # 't', parent 'a' unknown yet
        self.assertEqual(r.text(), "")
        r.apply_operation(dict(ops[0]))
        # 't' still buffered (its parent 'a' missing), only 'c' visible.
        self.assertEqual(r.text(), "c")
        r.apply_operation(dict(ops[1]))
        self.assertEqual(r.text(), "cat")
        # Delete arriving before its target insert.
        src2 = RGA("x")
        target = src2.insert(0, "z")
        src2.delete(0)
        ops2 = src2.export_operations()
        r2 = RGA("y")
        r2.apply_operation(dict(ops2[1]))  # delete first
        r2.apply_operation(dict(ops2[0]))  # then insert (already deleted)
        self.assertEqual(r2.text(), "")
        self.assertEqual(r2.tombstone_count(), 1)
        _ = ids

    def test_no_interleaving_anomaly_for_concurrent_runs(self):
        # Alice inserts "AA" run, Bob inserts "BB" run concurrently at same
        # spot: RGA keeps each run contiguous (no ABAB interleaving).
        base = RGA("base")
        base.insert(0, "x")
        a = base.fork("alice")
        b = base.fork("bob")
        a.insert(1, "A")
        a.insert(2, "A")
        b.insert(1, "B")
        b.insert(2, "B")
        a.merge(b)
        b.merge(a)
        self.assertEqual(a.text(), b.text())
        self.assertIn(a.text(), {"xAABB", "xBBAA"})


class TestOfflineQueue(unittest.TestCase):
    def test_causal_order_and_ack(self):
        q = OfflineQueue()
        q.enqueue({"kind": "delete", "op_id": (3, "s"), "target": (1, "s")}, "s")
        q.enqueue({"kind": "insert", "op_id": (1, "s"), "id": (1, "s"), "char": "a", "parent": ROOT}, "s")
        q.enqueue({"kind": "insert", "op_id": (2, "s"), "id": (2, "s"), "char": "b", "parent": (1, "s")}, "s")
        self.assertEqual([m.op["op_id"][0] for m in q.pending()], [1, 2, 3])
        self.assertEqual(len(q), 3)
        self.assertEqual(q.ack_op_ids([(1, "s")]), 1)
        self.assertEqual([m.op["op_id"][0] for m in q.pending()], [2, 3])
        q.ack_up_to(2)  # removes seqs 1,2 (lamport-3 delete, lamport-1 insert)
        self.assertEqual(len(q), 1)
        self.assertEqual(q.pending()[0].op["op_id"], (2, "s"))
        with self.assertRaises(ValueError):
            q.enqueue({"kind": "insert", "op_id": (2, "s"), "id": (2, "s"), "char": "x", "parent": (1, "s")}, "s")

    def test_ack_unknown_is_noop(self):
        q = OfflineQueue()
        self.assertEqual(q.ack_op_ids([(9, "s")]), 0)


class TestSyncClientServer(unittest.TestCase):
    def test_offline_edits_then_sync_converges(self):
        server = SyncServer()
        alice = SyncClient("alice")
        bob = SyncClient("bob")
        # Both work offline from empty.
        for ch in "hi":
            alice.local_insert(len(alice.text()), ch)
        for ch in "yo":
            bob.local_insert(len(bob.text()), ch)
        self.assertEqual(alice.pending_count, 2)
        self.assertEqual(bob.pending_count, 2)
        converge([alice, bob], server)
        self.assertEqual(alice.text(), bob.text())
        self.assertEqual(alice.text(), server.text())
        self.assertEqual(alice.pending_count, 0)
        self.assertEqual(bob.pending_count, 0)
        # Second sync is a no-op (no UI jump / no duplicate growth).
        before = alice.text()
        r = alice.sync(server)
        self.assertEqual(r["pulled"] + r["pushed"], 0)
        self.assertEqual(alice.text(), before)

    def test_optimistic_local_and_delayed_ack(self):
        server = SyncServer()
        c = SyncClient("c1")
        c.local_insert(0, "a")
        # Visible locally before any ack.
        self.assertEqual(c.text(), "a")
        self.assertEqual(server.text(), "")
        r = c.sync(server)
        self.assertEqual(r["pushed"], 1)
        self.assertEqual(r["remaining"], 0)
        self.assertEqual(server.text(), "a")
        # Concurrent remote edit arrives via pull without losing local text.
        other = SyncClient("c2")
        other.sync(server)
        other.local_insert(1, "b")
        other.sync(server)
        c.local_insert(1, "X")  # offline concurrent insert at same index
        converge([c, other], server)
        self.assertEqual(c.text(), other.text())
        self.assertEqual(c.text(), server.text())
        self.assertIn("X", c.text())
        self.assertIn("b", c.text())

    def test_causal_ordering_preserved_in_push(self):
        server = SyncServer()
        c = SyncClient("seq")
        c.local_insert(0, "a")
        c.local_insert(1, "b")  # parent is 'a'
        c.local_insert(2, "c")  # parent is 'b'
        c.local_delete(0)
        r = c.sync(server)
        self.assertEqual(r["pushed"], 4)
        self.assertEqual(server.text(), "bc")
        self.assertEqual([op["op_id"][0] for op in server.ops_since(0)], [1, 2, 3, 4])

    def test_three_clients_partition_heal(self):
        server = SyncServer()
        clients = [SyncClient(n) for n in ("u1", "u2", "u3")]
        # u1 seeds "abc" and syncs; others pull.
        for ch in "abc":
            clients[0].local_insert(len(clients[0].text()), ch)
        clients[0].sync(server)
        for c in clients[1:]:
            c.sync(server)
        # Partition: everyone edits offline concurrently.
        clients[0].local_insert(3, "1")
        clients[1].local_insert(0, "2")
        clients[2].local_delete(1)  # delete 'b'
        converge(clients, server, rounds=6)
        texts = {c.text() for c in clients} | {server.text()}
        self.assertEqual(len(texts), 1)
        t = texts.pop()
        self.assertIn("1", t)
        self.assertIn("2", t)
        self.assertNotIn("b", t)


class TestCompaction(unittest.TestCase):
    def test_leaf_tombstones_compacted_only_at_horizon(self):
        r = RGA("s")
        r.insert(0, "a")
        r.insert(1, "b")
        r.insert(2, "c")
        r.delete(2)  # 'c' tombstone leaf
        r.delete(0)  # 'a' tombstone, internal (parents 'b' chain via DFS tree)
        before_nodes = r.node_count()
        # Horizon below all lamports: nothing removed.
        self.assertEqual(r.compact({"s": 0}), 0)
        self.assertEqual(r.node_count(), before_nodes)
        removed = r.compact({"s": 100})
        self.assertGreaterEqual(removed, 1)
        self.assertEqual(r.text(), "b")
        self.assertLess(r.node_count(), before_nodes)
        # Internal tombstone anchoring 'b' must survive compaction.
        self.assertIn("b", r.text())

    def test_compaction_preserves_convergence_with_uncompacted_peer(self):
        a, b, _ = build_concurrent()
        a.merge(b)
        b.merge(a)
        text_before = a.text()
        horizon = {site: 10_000 for site in ("alice", "bob", "base")}
        a.compact(horizon)
        self.assertEqual(a.text(), text_before)
        # Late duplicate ops for compacted ids must not resurrect text.
        for op in b.export_operations():
            a.apply_operation(dict(op))
        self.assertEqual(a.text(), text_before)
        # New concurrent edits still converge between compacted & fresh peer.
        a.insert(len(a), "!")
        b.merge(a)
        a.merge(b)
        self.assertEqual(a.text(), b.text())
        self.assertTrue(a.text().endswith("!"))


if __name__ == "__main__":
    unittest.main()
