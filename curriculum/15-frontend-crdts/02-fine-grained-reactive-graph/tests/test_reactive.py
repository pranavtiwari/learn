"""Tests for Lesson 15-02: Signal / Computed / Effect / batch."""

import unittest

from reactive import Computed, Effect, Signal, batch


class TestSignalBasics(unittest.TestCase):
    def test_get_and_set(self):
        s = Signal(1)
        self.assertEqual(s.get(), 1)
        s.set(42)
        self.assertEqual(s.get(), 42)

    def test_peek_reads_without_tracking(self):
        s = Signal(1)
        seen = []
        eff = Effect(lambda: seen.append(s.peek()))
        self.assertEqual(seen, [1])
        s.set(2)
        s.set(3)
        # peek() never subscribed the effect, so it ran exactly once.
        self.assertEqual(seen, [1])
        self.assertEqual(s.peek(), 3)
        eff.dispose()

    def test_set_same_value_does_not_rerun_effect(self):
        s = Signal(1)
        seen = []
        eff = Effect(lambda: seen.append(s.get()))
        s.set(1)
        self.assertEqual(seen, [1])
        s.set(2)
        self.assertEqual(seen, [1, 2])
        s.set(2)
        self.assertEqual(seen, [1, 2])
        eff.dispose()

    def test_update_uses_current_value(self):
        s = Signal(10)
        s.update(lambda v: v + 5)
        self.assertEqual(s.peek(), 15)
        s.update(lambda v: v * 2)
        self.assertEqual(s.get(), 30)

    def test_update_triggers_effect(self):
        s = Signal(1)
        seen = []
        eff = Effect(lambda: seen.append(s.get()))
        s.update(lambda v: v + 1)
        self.assertEqual(seen, [1, 2])
        eff.dispose()

    def test_update_reads_untracked(self):
        # update() must read via peek(): if it tracked, the effect below
        # would subscribe to b and re-run when update sets it.
        a = Signal(1)
        b = Signal(10)
        seen = []
        done = []

        def fn():
            seen.append(a.get())
            if not done:
                done.append(True)
                b.update(lambda v: v + 1)

        eff = Effect(fn)
        self.assertEqual(seen, [1])
        b.set(99)
        self.assertEqual(seen, [1])
        eff.dispose()

    def test_set_with_raising_equality_still_stores_and_notifies(self):
        class BadEq:
            def __eq__(self, other):
                raise RuntimeError("boom")

        s = Signal(1)
        seen = []
        eff = Effect(lambda: seen.append(s.get()))
        bad = BadEq()
        s.set(bad)  # must not raise despite broken ==
        self.assertEqual(len(seen), 2)
        self.assertIs(seen[-1], bad)
        eff.dispose()

    def test_repr_shows_value(self):
        self.assertIn("7", repr(Signal(7)))


class TestComputed(unittest.TestCase):
    def test_caching_no_recompute_without_change(self):
        s = Signal(2)
        calls = []

        def fn():
            calls.append(1)
            return s.get() * 10

        c = Computed(fn)
        self.assertEqual(c.get(), 20)
        self.assertEqual(c.get(), 20)
        self.assertEqual(c.get(), 20)
        self.assertEqual(len(calls), 1)  # cached across repeated gets

    def test_recompute_after_dependency_set(self):
        s = Signal(2)
        calls = []

        def fn():
            calls.append(1)
            return s.get() * 10

        c = Computed(fn)
        self.assertEqual(c.get(), 20)
        s.set(3)
        self.assertEqual(c.get(), 30)
        self.assertEqual(len(calls), 2)
        self.assertEqual(c.get(), 30)
        self.assertEqual(len(calls), 2)

    def test_lazy_until_first_get(self):
        s = Signal(1)
        calls = []
        c = Computed(lambda: calls.append(1) or s.get())
        s.set(5)
        self.assertEqual(calls, [])  # nothing ran before first read
        self.assertEqual(c.get(), 5)
        self.assertEqual(len(calls), 1)

    def test_peek_recomputes_but_does_not_track(self):
        s = Signal(1)
        c = Computed(lambda: s.get() * 2)
        seen = []
        eff = Effect(lambda: seen.append(c.peek()))
        self.assertEqual(seen, [2])
        s.set(100)
        self.assertEqual(seen, [2])  # peek did not subscribe the effect
        self.assertEqual(c.peek(), 200)  # but peek itself is fresh
        eff.dispose()

    def test_chain_of_computeds(self):
        s = Signal(1)
        a = Computed(lambda: s.get() + 1)
        b = Computed(lambda: a.get() * 10)
        seen = []
        eff = Effect(lambda: seen.append(b.get()))
        self.assertEqual(seen, [20])
        s.set(2)
        self.assertEqual(seen, [20, 30])
        s.set(3)
        self.assertEqual(seen, [20, 30, 40])
        eff.dispose()

    def test_chain_minimal_recomputation(self):
        s = Signal(1)
        a_calls = []
        b_calls = []

        def fa():
            a_calls.append(1)
            return s.get() + 1

        def fb():
            b_calls.append(1)
            return a.get() * 2

        a = Computed(fa)
        b = Computed(fb)
        self.assertEqual(b.get(), 4)
        self.assertEqual(b.get(), 4)
        self.assertEqual((len(a_calls), len(b_calls)), (1, 1))
        s.set(10)
        self.assertEqual(b.get(), 22)
        self.assertEqual((len(a_calls), len(b_calls)), (2, 2))


class TestEffect(unittest.TestCase):
    def test_runs_immediately_and_on_change(self):
        s = Signal("a")
        seen = []
        eff = Effect(lambda: seen.append(s.get()))
        self.assertEqual(seen, ["a"])
        s.set("b")
        # flush is synchronous: effect already re-ran before set returned
        self.assertEqual(seen, ["a", "b"])
        eff.dispose()

    def test_run_counts(self):
        s = Signal(0)
        runs = []
        eff = Effect(lambda: runs.append(s.get()))
        self.assertEqual(len(runs), 1)
        s.set(1)
        self.assertEqual(len(runs), 2)
        s.set(1)  # same value: no rerun
        self.assertEqual(len(runs), 2)
        s.set(2)
        self.assertEqual(len(runs), 3)
        eff.dispose()

    def test_effects_run_in_creation_order(self):
        s = Signal(0)
        order = []
        e1 = Effect(lambda: order.append(("e1", s.get())))
        e2 = Effect(lambda: order.append(("e2", s.get())))
        order.clear()
        s.set(1)
        self.assertEqual(order, [("e1", 1), ("e2", 1)])
        e1.dispose()
        e2.dispose()

    def test_dispose_stops_reruns(self):
        s = Signal(1)
        seen = []
        eff = Effect(lambda: seen.append(s.get()))
        eff.dispose()
        s.set(2)
        s.set(3)
        self.assertEqual(seen, [1])

    def test_double_dispose_is_ok(self):
        s = Signal(1)
        eff = Effect(lambda: s.get())
        eff.dispose()
        eff.dispose()  # idempotent: must not raise
        s.set(2)

    def test_dispose_inside_batch_prevents_flush_run(self):
        s = Signal(1)
        seen = []
        eff = Effect(lambda: seen.append(s.get()))
        with batch():
            s.set(2)
            eff.dispose()
        self.assertEqual(seen, [1])


class TestDiamond(unittest.TestCase):
    def test_diamond_is_glitch_free(self):
        s = Signal(1)
        a = Computed(lambda: s.get() * 2)
        b = Computed(lambda: s.get() + 10)
        pairs = []
        eff = Effect(lambda: pairs.append((a.get(), b.get())))
        self.assertEqual(pairs, [(2, 11)])
        s.set(2)
        # exactly one new pair, fully fresh -- never the mixed (2, 12)
        self.assertEqual(pairs, [(2, 11), (4, 12)])
        s.set(3)
        self.assertEqual(pairs, [(2, 11), (4, 12), (6, 13)])
        for x, y in pairs:
            self.assertEqual(y, x // 2 + 10)
        eff.dispose()

    def test_deeper_diamond_never_mixed(self):
        s = Signal(0)
        a = Computed(lambda: s.get() + 1)
        b = Computed(lambda: a.get() * 2)
        c = Computed(lambda: s.get() * 100)
        seen = []
        eff = Effect(lambda: seen.append((b.get(), c.get())))
        for v in range(1, 6):
            s.set(v)
        expected = [((v + 1) * 2, v * 100) for v in range(0, 6)]
        self.assertEqual(seen, expected)
        eff.dispose()


class TestDynamicDependencies(unittest.TestCase):
    def test_branch_switch_drops_stale_subscription(self):
        cond = Signal(True)
        x = Signal(1)
        y = Signal(100)
        seen = []

        def fn():
            seen.append(x.get() if cond.get() else y.get())

        eff = Effect(fn)
        self.assertEqual(seen, [1])
        x.set(2)
        self.assertEqual(seen, [1, 2])
        cond.set(False)
        self.assertEqual(seen, [1, 2, 100])
        x.set(999)  # stale branch: must NOT rerun
        self.assertEqual(seen, [1, 2, 100])
        y.set(101)  # live branch: reruns
        self.assertEqual(seen, [1, 2, 100, 101])
        cond.set(True)  # switching back re-subscribes to x (now 999)
        self.assertEqual(seen, [1, 2, 100, 101, 999])
        y.set(555)  # now stale
        self.assertEqual(seen, [1, 2, 100, 101, 999])
        eff.dispose()

    def test_computed_dynamic_branch(self):
        cond = Signal(True)
        x = Signal(1)
        y = Signal(100)
        c = Computed(lambda: x.get() if cond.get() else y.get())
        seen = []
        eff = Effect(lambda: seen.append(c.get()))
        self.assertEqual(seen, [1])
        cond.set(False)
        self.assertEqual(seen, [1, 100])
        x.set(999)
        self.assertEqual(seen, [1, 100])
        y.set(101)
        self.assertEqual(seen, [1, 100, 101])
        eff.dispose()


class TestBatch(unittest.TestCase):
    def test_multiple_sets_one_effect_run(self):
        s = Signal(1)
        seen = []
        eff = Effect(lambda: seen.append(s.get()))
        with batch():
            s.set(2)
            s.set(3)
            self.assertEqual(seen, [1])  # deferred inside the block
        self.assertEqual(seen, [1, 3])  # exactly one run, final value
        eff.dispose()

    def test_computed_get_inside_batch_is_fresh(self):
        s = Signal(1)
        c = Computed(lambda: s.get() * 10)
        seen = []
        eff = Effect(lambda: seen.append(c.get()))
        with batch():
            s.set(2)
            self.assertEqual(c.get(), 20)  # pull is fresh even in batch
            self.assertEqual(seen, [10])  # but effect still deferred
        self.assertEqual(seen, [10, 20])
        eff.dispose()

    def test_nested_batch_inner_exit_does_not_flush(self):
        s = Signal(1)
        seen = []
        eff = Effect(lambda: seen.append(s.get()))
        with batch():
            s.set(2)
            with batch():
                s.set(3)
            self.assertEqual(seen, [1])  # inner exit: still deferred
            s.set(4)
            self.assertEqual(seen, [1])
        self.assertEqual(seen, [1, 4])
        eff.dispose()

    def test_batch_two_signals_one_run(self):
        a = Signal(1)
        b = Signal(2)
        seen = []
        eff = Effect(lambda: seen.append((a.get(), b.get())))
        with batch():
            a.set(10)
            b.set(20)
        self.assertEqual(seen, [(1, 2), (10, 20)])
        eff.dispose()

    def test_batch_then_normal_set_flushes_again(self):
        s = Signal(1)
        seen = []
        eff = Effect(lambda: seen.append(s.get()))
        with batch():
            s.set(2)
        s.set(3)
        self.assertEqual(seen, [1, 2, 3])
        eff.dispose()

    def test_exception_in_batch_still_resets_and_flushes(self):
        s = Signal(1)
        seen = []
        eff = Effect(lambda: seen.append(s.get()))

        def boom():
            with batch():
                s.set(2)
                raise ValueError("boom")

        with self.assertRaises(ValueError):
            boom()
        # outermost exit flushed despite the exception
        self.assertEqual(seen, [1, 2])
        s.set(3)  # batch depth was reset: normal flushing works again
        self.assertEqual(seen, [1, 2, 3])
        eff.dispose()


if __name__ == "__main__":
    unittest.main()
