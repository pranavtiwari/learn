"""Tests for lesson 15-01: State-based and delta-state CRDTs from scratch."""

from __future__ import annotations

import random
import unittest

from crdts import GCounter, LWWElementSet, ORSet, PNCounter


class TestGCounter(unittest.TestCase):
    def test_increment_and_negative_guard(self) -> None:
        c = GCounter("n1")
        c.increment()
        c.increment(4)
        self.assertEqual(c.value(), 5)
        with self.assertRaises(ValueError):
            c.increment(-1)

    def test_semilattice_laws_and_delta_sync(self) -> None:
        a = GCounter("a")
        b = GCounter("b")
        c = GCounter("c")
        a.increment(3)
        b.increment(5)
        c.increment(2)
        b.merge(a)  # b knows {a:3, b:5}
        a.increment(4)  # a now has {a:7}

        # Commutativity
        self.assertEqual(a.merged(b).state(), b.merged(a).state())
        self.assertEqual(a.merged(b).value(), 12)

        # Associativity
        left = a.merged(b).merged(c)
        right = a.merged(b.merged(c))
        self.assertEqual(left.state(), right.state())

        # Idempotency
        self.assertEqual(a.merged(a).state(), a.state())

        # Delta-state transfer sends only changed node keys
        delta = a.delta_since(b.state())
        self.assertEqual(delta.state(), {"a": 7})
        b.merge(delta)
        self.assertEqual(b.value(), 12)


class TestPNCounter(unittest.TestCase):
    def test_inc_dec_and_semilattice_convergence(self) -> None:
        r1 = PNCounter("r1")
        r2 = PNCounter("r2")
        r3 = PNCounter("r3")

        r1.increment(5)
        r1.decrement(8)  # -3 on r1
        r2.increment(10)
        r3.decrement(2)

        with self.assertRaises(ValueError):
            r1.decrement(-3)

        # Commutativity & associativity
        self.assertEqual(r1.merged(r2).value(), r2.merged(r1).value())
        self.assertEqual(
            r1.merged(r2).merged(r3).value(),
            r1.merged(r2.merged(r3)).value(),
        )
        self.assertEqual(r1.merged(r2).merged(r3).value(), 5)
        # Idempotency
        self.assertEqual(r1.merged(r1).value(), -3)


class TestLWWElementSet(unittest.TestCase):
    def test_add_remove_bias_and_clock_skew_pitfall(self) -> None:
        add_wins = LWWElementSet(bias="add")
        add_wins.add("x", 10)
        add_wins.remove("x", 10)
        self.assertTrue(add_wins.contains("x"))

        rem_wins = LWWElementSet(bias="remove")
        rem_wins.add("x", 10)
        rem_wins.remove("x", 10)
        self.assertFalse(rem_wins.contains("x"))

        # Concurrent add with slightly slower clock (ts=9) loses to remove (ts=10)
        r1 = LWWElementSet(bias="add")
        r2 = LWWElementSet(bias="add")
        r1.remove("item", 10)
        r2.add("item", 9)
        self.assertEqual(r1.merged(r2).elements(), r2.merged(r1).elements())
        self.assertFalse(r1.merged(r2).contains("item"))

    def test_semilattice_laws(self) -> None:
        s1, s2, s3 = LWWElementSet(), LWWElementSet(), LWWElementSet()
        s1.add("a", 1)
        s2.add("a", 3)
        s2.remove("a", 2)
        s3.remove("a", 4)
        s3.add("b", 5)

        self.assertEqual(s1.merged(s2).elements(), s2.merged(s1).elements())
        self.assertEqual(
            s1.merged(s2).merged(s3).elements(),
            s1.merged(s2.merged(s3)).elements(),
        )
        self.assertEqual(s1.merged(s1).elements(), s1.elements())

    def test_bias_mismatch_non_positive_and_stale_timestamps(self) -> None:
        add_bias = LWWElementSet(bias="add")
        rem_bias = LWWElementSet(bias="remove")
        with self.assertRaises(ValueError):
            add_bias.merge(rem_bias)
        with self.assertRaises(ValueError):
            add_bias.merged(rem_bias)

        # Non-positive timestamps (ts <= 0) must still be tracked accurately.
        s = LWWElementSet(bias="add")
        s.add("zero", 0)
        s.add("neg", -5)
        self.assertTrue(s.contains("zero"))
        self.assertTrue(s.contains("neg"))
        s.remove("neg", -4)
        self.assertFalse(s.contains("neg"))

        # Stale lower timestamps must never overwrite newer timestamps.
        s.add("fresh", 10)
        s.add("fresh", 2)  # stale add
        s.remove("fresh", 8)  # older than add ts=10
        self.assertTrue(s.contains("fresh"))
        s.remove("fresh", 15)
        s.remove("fresh", 3)  # stale remove must not lower remove ts=15
        s.add("fresh", 14)  # still < 15
        self.assertFalse(s.contains("fresh"))


class TestORSet(unittest.TestCase):
    def test_concurrent_add_remove_add_wins_without_clocks(self) -> None:
        r1 = ORSet("r1")
        r2 = ORSet("r2")

        # Initial shared add synced to r2
        r1.add("doc")
        r2.merge(r1)
        self.assertIn("doc", r2.elements())

        # Partition: r1 removes observed "doc", while r2 concurrently adds "doc" again
        r1.remove("doc")
        r2.add("doc")
        self.assertNotIn("doc", r1.elements())

        # Concurrent add created a fresh tag unobserved by r1's remove -> add wins!
        m1 = r1.merged(r2)
        m2 = r2.merged(r1)
        self.assertEqual(m1.elements(), m2.elements())
        self.assertIn("doc", m1.elements())

        # Re-add after remove on same replica
        m1.remove("doc")
        self.assertNotIn("doc", m1.elements())
        m1.add("doc")
        self.assertIn("doc", m1.elements())

    def test_out_of_order_tombstones_and_delta_sync(self) -> None:
        r1 = ORSet("r1")
        r2 = ORSet("r2")
        r3 = ORSet("r3")

        r1.add("alpha")
        r1.add("beta")
        r2.merge(r1)

        # Remove alpha on r2, add gamma on r1
        r2.remove("alpha")
        r1.add("gamma")

        # Incremental delta from r2 -> r3 and r1 -> r3
        known3, tomb3 = r3.known_tags()
        d23 = r2.delta_since(known3, tomb3)
        adds23, _ = d23.known_tags()
        self.assertEqual(len(adds23), 2)
        self.assertEqual(d23.elements(), {"beta"})
        r3.merge(d23)

        known3, tomb3 = r3.known_tags()
        d13 = r1.delta_since(known3, tomb3)
        adds13, _ = d13.known_tags()
        self.assertEqual(len(adds13), 1)
        self.assertEqual(d13.elements(), {"gamma"})
        r3.merge(d13)

        # delta_since excludes tags already present in peer_tombstones
        d_excluded = r1.delta_since(set(), adds13 | known3)
        excl_adds, _ = d_excluded.known_tags()
        self.assertEqual(excl_adds, set())

        # Compare against full-state merges in different order
        full = r1.merged(r2)
        self.assertEqual(r3.elements(), full.elements())
        self.assertEqual(r3.elements(), {"beta", "gamma"})

        # Out-of-order tombstone-only delta arrives before add tags!
        late_add = ORSet("late")
        late_add.add("solo")
        remover = late_add.copy("rem")
        remover.remove("solo")
        _, empty_tombs = ORSet("recv").known_tags()
        tomb_only = remover.delta_since({("late", 1)}, empty_tombs)

        recv = ORSet("recv")
        recv.merge(tomb_only)
        recv.merge(late_add)
        self.assertNotIn("solo", recv.elements())

    def test_orset_copy_node_id_tag_uniqueness(self) -> None:
        r1 = ORSet("r1")
        t1 = r1.add("x")
        r1.remove("x")

        r2 = ORSet("r2")
        r2.merge(r1)

        # Copying r2 with node_id="r1" must initialize _seq past existing ("r1", 1) tags.
        cloned = r2.copy(node_id="r1")
        t2 = cloned.add("x")
        self.assertNotEqual(t1, t2)
        self.assertGreater(t2[1], t1[1])
        self.assertTrue(cloned.contains("x"))

        # Merging back into r1 must keep "x" alive (t2 is not shadowed by t1's tombstone).
        r1.merge(cloned)
        self.assertTrue(r1.contains("x"))

    def test_orset_semilattice_laws_and_merge_non_aliasing(self) -> None:
        a = ORSet("a")
        b = ORSet("b")
        c = ORSet("c")
        a.add("x")
        b.add("x")
        b.add("y")
        c.merge(b)
        c.remove("x")
        c.add("z")

        # Commutativity, associativity, idempotency
        self.assertEqual(a.merged(b).elements(), b.merged(a).elements())
        self.assertEqual(a.merged(b).known_tags(), b.merged(a).known_tags())
        self.assertEqual(
            a.merged(b).merged(c).known_tags(),
            a.merged(b.merged(c)).known_tags(),
        )
        self.assertEqual(a.merged(a).known_tags(), a.known_tags())

        # Non-aliasing: mutating source after merge/merged must not affect recipient.
        target = ORSet("t")
        target.merge(b)
        b.remove("y")
        b.add("new_b")
        self.assertEqual(target.elements(), {"x", "y"})

        g1, g2 = GCounter("g1"), GCounter("g2")
        g2.increment(3)
        g1.merge(g2)
        g2.increment(5)
        self.assertEqual(g1.value(), 3)

        p1, p2 = PNCounter("p1"), PNCounter("p2")
        p2.increment(4)
        p1.merge(p2)
        p2.decrement(2)
        self.assertEqual(p1.value(), 4)

        l1, l2 = LWWElementSet(), LWWElementSet()
        l2.add("k", 1)
        l1.merge(l2)
        l2.remove("k", 2)
        self.assertTrue(l1.contains("k"))


class TestChaosNetworkConvergence(unittest.TestCase):
    def test_partition_reorder_duplicate_delivery_convergence(self) -> None:
        rng = random.Random(2026)
        nodes = [f"n{i}" for i in range(5)]

        gcs = [GCounter(n) for n in nodes]
        pns = [PNCounter(n) for n in nodes]
        lwws = [LWWElementSet(bias="add") for _ in nodes]
        ors = [ORSet(n) for n in nodes]

        # Simulate partition into {0,1} and {2,3,4} with queued out-of-order/duplicated snapshots
        in_flight_gc: list[tuple[int, GCounter]] = []
        in_flight_pn: list[tuple[int, PNCounter]] = []
        in_flight_lww: list[tuple[int, LWWElementSet]] = []
        in_flight_or: list[tuple[int, ORSet]] = []

        ts = 1
        for step in range(40):
            ts += 1
            idx = rng.randrange(len(nodes))
            amt = rng.randint(1, 5)
            gcs[idx].increment(amt)
            if rng.random() < 0.6:
                pns[idx].increment(amt)
            else:
                pns[idx].decrement(amt)

            elem = f"k-{rng.randrange(6)}"
            if rng.random() < 0.65:
                lwws[idx].add(elem, ts)
                ors[idx].add(elem)
            else:
                lwws[idx].remove(elem, ts)
                ors[idx].remove(elem)

            # Enqueue gossip inside current partition only (first 25 steps)
            peer = rng.randrange(len(nodes))
            if step < 25 and ((idx < 2) != (peer < 2)):
                continue
            copies = rng.choice([1, 1, 2])  # occasional duplicate delivery
            for _ in range(copies):
                if rng.random() > 0.2:  # 20% drop before final heal
                    in_flight_gc.append((peer, gcs[idx].copy()))
                    in_flight_pn.append((peer, pns[idx].copy()))
                    in_flight_lww.append((peer, lwws[idx].copy()))
                    in_flight_or.append((peer, ors[idx].copy()))

        # Deliver all queued messages in shuffled order
        for q, target_list in [
            (in_flight_gc, gcs),
            (in_flight_pn, pns),
            (in_flight_lww, lwws),
            (in_flight_or, ors),
        ]:
            rng.shuffle(q)
            for peer, snap in q:
                target_list[peer].merge(snap)

        # Partition heals: run all-to-all gossip in random order
        pairs = [(i, j) for i in range(len(nodes)) for j in range(len(nodes)) if i != j]
        rng.shuffle(pairs)
        for i, j in pairs:
            gcs[j].merge(gcs[i].copy())
            pns[j].merge(pns[i].copy())
            lwws[j].merge(lwws[i].copy())
            ors[j].merge(ors[i].copy())
        # Second reverse pass ensures full transitive closure regardless of random pair order
        rng.shuffle(pairs)
        for i, j in pairs:
            gcs[j].merge(gcs[i].copy())
            pns[j].merge(pns[i].copy())
            lwws[j].merge(lwws[i].copy())
            ors[j].merge(ors[i].copy())

        for i in range(1, len(nodes)):
            self.assertEqual(gcs[i].value(), gcs[0].value())
            self.assertEqual(gcs[i].state(), gcs[0].state())
            self.assertEqual(pns[i].value(), pns[0].value())
            self.assertEqual(lwws[i].elements(), lwws[0].elements())
            self.assertEqual(ors[i].elements(), ors[0].elements())


if __name__ == "__main__":
    unittest.main()
