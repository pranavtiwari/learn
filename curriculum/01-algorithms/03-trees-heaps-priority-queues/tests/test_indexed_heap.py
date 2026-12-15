import random
import unittest

from indexed_heap import IndexedMinHeap, Scheduler, SortedSet


class TestIndexedMinHeap(unittest.TestCase):
    def test_push_pop_ordering(self) -> None:
        h = IndexedMinHeap()
        h.push(5, "e")
        h.push(1, "a")
        h.push(3, "c")
        h.push(2, "b")
        h.push(4, "d")
        self.assertEqual(len(h), 5)
        got = [h.pop() for _ in range(5)]
        self.assertEqual(
            got,
            [(1, "a"), (2, "b"), (3, "c"), (4, "d"), (5, "e")],
        )
        self.assertEqual(len(h), 0)

    def test_equal_priority_fifo(self) -> None:
        h = IndexedMinHeap()
        for name in ["first", "second", "third", "fourth"]:
            h.push(7, name)
        h.push(1, "earlier-by-priority")
        h.push(9, "later-by-priority")
        got = [h.pop()[1] for _ in range(6)]
        self.assertEqual(
            got,
            ["earlier-by-priority", "first", "second", "third", "fourth", "later-by-priority"],
        )

    def test_items_never_compared(self) -> None:
        # object() instances are not orderable; the heap must tie-break
        # on insertion sequence only, never compare items.
        h = IndexedMinHeap()
        items = [object(), object(), object()]
        for it in items:
            h.push(1, it)  # all equal priority
        popped = [h.pop()[1] for _ in range(3)]
        self.assertEqual(popped, items)

    def test_peek_no_mutation(self) -> None:
        h = IndexedMinHeap()
        h.push(3, "c")
        h.push(1, "a")
        h.push(2, "b")
        self.assertEqual(h.peek(), (1, "a"))
        self.assertEqual(h.peek(), (1, "a"))
        self.assertEqual(len(h), 3)
        self.assertEqual(h.pop(), (1, "a"))
        self.assertEqual(h.peek(), (2, "b"))
        self.assertEqual(len(h), 2)

    def test_handles_monotonic_never_reused_and_contains(self) -> None:
        h = IndexedMinHeap()
        h1 = h.push(2, "b")
        h2 = h.push(1, "a")
        self.assertEqual((h1, h2), (0, 1))
        self.assertIn(h1, h)
        self.assertIn(h2, h)
        self.assertEqual(h.pop(), (1, "a"))  # pops h2's entry
        self.assertNotIn(h2, h)
        self.assertIn(h1, h)
        h3 = h.push(0, "z")
        self.assertEqual(h3, 2)  # handle 1 is not reused
        self.assertIn(h3, h)
        self.assertNotIn(999, h)

    def test_update_priority_decrease_promotes(self) -> None:
        h = IndexedMinHeap()
        h.push(1, "a")
        h.push(5, "b")
        hb = h.push(9, "c")
        h.update_priority(hb, 0)  # decrease: "c" jumps to front
        self.assertEqual(h.peek(), (0, "c"))
        self.assertEqual([h.pop()[1] for _ in range(3)], ["c", "a", "b"])

    def test_update_priority_increase_demotes(self) -> None:
        h = IndexedMinHeap()
        ha = h.push(1, "a")
        h.push(5, "b")
        h.push(9, "c")
        h.update_priority(ha, 100)  # increase: "a" sinks to the back
        self.assertEqual(h.peek(), (5, "b"))
        self.assertEqual([h.pop() for _ in range(3)],
                         [(5, "b"), (9, "c"), (100, "a")])

    def test_update_priority_same_value_keeps_fifo(self) -> None:
        h = IndexedMinHeap()
        ha = h.push(5, "a")
        h.push(5, "b")
        h.push(5, "c")
        h.update_priority(ha, 5)
        self.assertEqual([h.pop()[1] for _ in range(3)], ["a", "b", "c"])

    def test_remove_middle(self) -> None:
        h = IndexedMinHeap()
        hs = [h.push(p, chr(ord("a") + i)) for i, p in enumerate([5, 1, 4, 2, 3])]
        # hs[2] is priority 4, item "c" (not min/max)
        self.assertEqual(h.remove(hs[2]), (4, "c"))
        self.assertNotIn(hs[2], h)
        self.assertEqual(len(h), 4)
        self.assertEqual(
            [h.pop() for _ in range(4)],
            [(1, "b"), (2, "d"), (3, "e"), (5, "a")],
        )

    def test_remove_min_and_max(self) -> None:
        h = IndexedMinHeap()
        ha = h.push(1, "a")
        h.push(5, "e")
        hc = h.push(3, "c")
        self.assertEqual(h.remove(ha), (1, "a"))
        self.assertEqual(h.remove(hc), (3, "c"))
        self.assertEqual(h.pop(), (5, "e"))

    def test_stale_handles_raise_keyerror(self) -> None:
        h = IndexedMinHeap()
        ha = h.push(1, "a")
        hb = h.push(2, "b")
        hc = h.push(3, "c")
        self.assertEqual(h.pop(), (1, "a"))  # ha now stale
        with self.assertRaises(KeyError):
            h.update_priority(ha, 0)
        with self.assertRaises(KeyError):
            h.remove(ha)

        self.assertEqual(h.remove(hb), (2, "b"))  # hb now stale
        with self.assertRaises(KeyError):
            h.update_priority(hb, 0)
        with self.assertRaises(KeyError):
            h.remove(hb)

        with self.assertRaises(KeyError):
            h.update_priority(9999, 0)
        with self.assertRaises(KeyError):
            h.remove(9999)

        # surviving handle still works
        h.update_priority(hc, 0)
        self.assertEqual(h.pop(), (0, "c"))

    def test_empty_pop_peek_indexerror(self) -> None:
        h = IndexedMinHeap()
        with self.assertRaises(IndexError):
            h.pop()
        with self.assertRaises(IndexError):
            h.peek()
        h.push(1, "a")
        h.pop()
        with self.assertRaises(IndexError):
            h.pop()
        with self.assertRaises(IndexError):
            h.peek()

    def test_float_priorities(self) -> None:
        h = IndexedMinHeap()
        h.push(2.5, "b")
        h.push(1.25, "a")
        h.push(2, "c")  # int priority comparable with floats
        self.assertEqual([h.pop()[1] for _ in range(3)], ["a", "c", "b"])

    def test_randomized_model_against_sorted_oracle(self) -> None:
        rng = random.Random(20240103)
        h = IndexedMinHeap()
        # oracle: handle -> (priority, seq, item); seq == handle here
        oracle: dict[int, tuple[int, int, str]] = {}
        next_expected_handle = 0

        def oracle_min() -> tuple[int, str]:
            _handle, (prio, _seq, item) = min(
                oracle.items(), key=lambda kv: (kv[1][0], kv[1][1])
            )
            return (prio, item)

        for step in range(500):
            live = list(oracle.keys())
            choices = ["push", "push", "push"]
            if live:
                choices += ["pop", "update", "remove", "peek"]
            op = rng.choice(choices)

            if op == "push":
                prio = rng.randint(0, 20)  # small range forces ties
                item = f"item-{step}"
                handle = h.push(prio, item)
                self.assertEqual(handle, next_expected_handle)
                next_expected_handle += 1
                oracle[handle] = (prio, handle, item)
            elif op == "peek":
                self.assertEqual(h.peek(), oracle_min())
            elif op == "pop":
                expected = oracle_min()
                self.assertEqual(h.pop(), expected)
                min_handle = min(oracle, key=lambda hd: (oracle[hd][0], oracle[hd][1]))
                del oracle[min_handle]
            elif op == "update":
                hd = rng.choice(live)
                new_prio = rng.randint(0, 20)
                h.update_priority(hd, new_prio)
                _old_p, seq, item = oracle[hd]
                oracle[hd] = (new_prio, seq, item)
            elif op == "remove":
                hd = rng.choice(live)
                prio, _seq, item = oracle.pop(hd)
                self.assertEqual(h.remove(hd), (prio, item))
                self.assertNotIn(hd, h)

            self.assertEqual(len(h), len(oracle))

        # Drain: pop sequence must match the oracle order exactly.
        expected_seq = [
            (p, it)
            for p, _s, it in sorted(oracle.values(), key=lambda v: (v[0], v[1]))
        ]
        got_seq = []
        while len(h) > 0:
            got_seq.append(h.pop())
        self.assertEqual(got_seq, expected_seq)


class TestScheduler(unittest.TestCase):
    def test_due_ordering_and_schedule_order_ties(self) -> None:
        s = Scheduler()
        s.schedule("t-late", 30, "late-payload")
        s.schedule("t-early", 10, "early-payload")
        s.schedule("t-mid-a", 20, "mid-a-payload")
        s.schedule("t-mid-b", 20, "mid-b-payload")
        got = s.advance(30)
        self.assertEqual(
            got,
            ["early-payload", "mid-a-payload", "mid-b-payload", "late-payload"],
        )
        self.assertEqual(len(s), 0)

    def test_cancel_then_not_fired(self) -> None:
        s = Scheduler()
        s.schedule("a", 10, "A")
        s.schedule("b", 10, "B")
        self.assertTrue(s.cancel("a"))
        self.assertFalse(s.cancel("a"))  # already gone
        self.assertFalse(s.cancel("missing"))
        self.assertNotIn("a", s)
        self.assertIn("b", s)
        self.assertEqual(s.advance(10), ["B"])

    def test_duplicate_live_task_id_valueerror(self) -> None:
        s = Scheduler()
        s.schedule("a", 10, "A")
        with self.assertRaises(ValueError):
            s.schedule("a", 20, "A2")
        # After firing, the id is free again.
        self.assertEqual(s.advance(10), ["A"])
        s.schedule("a", 5, "A-again")
        self.assertEqual(s.advance(5), ["A-again"])
        # After cancelling, the id is free again too.
        s.schedule("b", 5, "B")
        self.assertTrue(s.cancel("b"))
        s.schedule("b", 6, "B2")
        self.assertEqual(s.advance(6), ["B2"])

    def test_next_run_at(self) -> None:
        s = Scheduler()
        self.assertIsNone(s.next_run_at())
        s.schedule("late", 50, "L")
        self.assertEqual(s.next_run_at(), 50)
        s.schedule("early", 10, "E")
        self.assertEqual(s.next_run_at(), 10)
        s.advance(10)
        self.assertEqual(s.next_run_at(), 50)
        s.advance(50)
        self.assertIsNone(s.next_run_at())

    def test_partial_advance_leaves_future_tasks(self) -> None:
        s = Scheduler()
        s.schedule("a", 10, "A")
        s.schedule("b", 20, "B")
        s.schedule("c", 30, "C")
        self.assertEqual(s.advance(15), ["A"])
        self.assertEqual(len(s), 2)
        self.assertIn("b", s)
        self.assertIn("c", s)
        self.assertEqual(s.advance(15), [])  # nothing new due
        self.assertEqual(s.advance(30), ["B", "C"])
        self.assertEqual(len(s), 0)

    def test_len_and_contains(self) -> None:
        s = Scheduler()
        self.assertEqual(len(s), 0)
        self.assertNotIn("x", s)
        s.schedule("x", 1, "X")
        s.schedule("y", 2, "Y")
        self.assertEqual(len(s), 2)
        self.assertIn("x", s)
        self.assertIn("y", s)


class TestSortedSet(unittest.TestCase):
    def test_add_contains_len_iter_sorted(self) -> None:
        s = SortedSet()
        for v in [5, 1, 3, 1, 5, 2, 4]:  # duplicates ignored
            s.add(v)
        self.assertEqual(len(s), 5)
        self.assertEqual(list(s), [1, 2, 3, 4, 5])
        for v in [1, 2, 3, 4, 5]:
            self.assertIn(v, s)
        self.assertNotIn(0, s)
        self.assertNotIn(6, s)

    def test_discard_present_and_absent(self) -> None:
        s = SortedSet()
        for v in [1, 2, 3]:
            s.add(v)
        s.discard(2)
        self.assertEqual(list(s), [1, 3])
        s.discard(2)  # absent: no error, like set.discard
        s.discard(99)
        self.assertEqual(list(s), [1, 3])
        self.assertEqual(len(s), 2)

    def test_range_inclusive_both_ends(self) -> None:
        s = SortedSet()
        for v in [10, 20, 30, 40, 50]:
            s.add(v)
        self.assertEqual(s.range(20, 40), [20, 30, 40])  # both ends included
        self.assertEqual(s.range(10, 50), [10, 20, 30, 40, 50])
        self.assertEqual(s.range(20, 20), [20])
        self.assertEqual(s.range(21, 39), [30])
        self.assertEqual(s.range(0, 9), [])
        self.assertEqual(s.range(51, 60), [])
        self.assertEqual(s.range(15, 45), [20, 30, 40])

    def test_range_strings(self) -> None:
        s = SortedSet()
        for w in ["cherry", "apple", "banana", "date"]:
            s.add(w)
        self.assertEqual(s.range("banana", "cherry"), ["banana", "cherry"])
        self.assertEqual(list(s), ["apple", "banana", "cherry", "date"])

    def test_min_max(self) -> None:
        s = SortedSet()
        s.add(7)
        s.add(3)
        s.add(9)
        self.assertEqual(s.min(), 3)
        self.assertEqual(s.max(), 9)
        s.discard(3)
        s.discard(9)
        self.assertEqual(s.min(), 7)
        self.assertEqual(s.max(), 7)

    def test_min_max_empty_raises_valueerror(self) -> None:
        s = SortedSet()
        with self.assertRaises(ValueError):
            s.min()
        with self.assertRaises(ValueError):
            s.max()
        s.add(1)
        s.discard(1)
        with self.assertRaises(ValueError):
            s.min()
        with self.assertRaises(ValueError):
            s.max()


if __name__ == "__main__":
    unittest.main()
