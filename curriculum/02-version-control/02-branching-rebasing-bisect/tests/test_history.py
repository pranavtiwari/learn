import math
import unittest

from history import (
    Reflog,
    ReflogEntry,
    apply_rebase,
    bisect_commits,
    bisect_first_bad,
    is_ancestor,
    merge_base,
    reachable,
    rebase_plan,
)


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

# Diamond: O -> A -> A2 \
#          O -> B -> B2  -> M (merge)
DIAMOND = {
    "O": [],
    "A": ["O"],
    "A2": ["A"],
    "B": ["O"],
    "B2": ["B"],
    "M": ["A2", "B2"],
}

# Linear main: O -> m1 -> m2 ; feature branched from O: f1 -> f2
REBASE_GRAPH = {
    "O": [],
    "m1": ["O"],
    "m2": ["m1"],
    "f1": ["O"],
    "f2": ["f1"],
}


class TestReachable(unittest.TestCase):
    def test_linear_chain(self):
        self.assertEqual(reachable(DIAMOND, "A2"), {"O", "A", "A2"})

    def test_merge_commit_reaches_both_sides(self):
        self.assertEqual(
            reachable(DIAMOND, "M"), {"O", "A", "A2", "B", "B2", "M"}
        )

    def test_root_reaches_only_itself(self):
        self.assertEqual(reachable(DIAMOND, "O"), {"O"})

    def test_unknown_tip_treated_as_parentless(self):
        self.assertEqual(reachable(DIAMOND, "ghost"), {"ghost"})

    def test_parent_referenced_but_not_a_key(self):
        graph = {"a": ["missing"], "b": ["a"]}
        self.assertEqual(reachable(graph, "b"), {"a", "b", "missing"})


class TestIsAncestor(unittest.TestCase):
    def test_proper_ancestor(self):
        self.assertTrue(is_ancestor(DIAMOND, "O", "M"))
        self.assertTrue(is_ancestor(DIAMOND, "B2", "M"))
        self.assertTrue(is_ancestor(DIAMOND, "A", "A2"))

    def test_equal_counts_as_ancestor(self):
        self.assertTrue(is_ancestor(DIAMOND, "A2", "A2"))
        self.assertTrue(is_ancestor(DIAMOND, "O", "O"))

    def test_non_ancestors(self):
        self.assertFalse(is_ancestor(DIAMOND, "A2", "B2"))
        self.assertFalse(is_ancestor(DIAMOND, "M", "A2"))
        self.assertFalse(is_ancestor(DIAMOND, "A", "B"))

    def test_unknown_ids(self):
        self.assertTrue(is_ancestor(DIAMOND, "ghost", "ghost"))
        self.assertFalse(is_ancestor(DIAMOND, "ghost", "A2"))
        self.assertFalse(is_ancestor(DIAMOND, "A2", "ghost"))


class TestMergeBase(unittest.TestCase):
    def test_diamond(self):
        self.assertEqual(merge_base(DIAMOND, "A2", "B2"), "O")

    def test_one_side_is_ancestor_of_other(self):
        self.assertEqual(merge_base(DIAMOND, "M", "B2"), "B2")
        self.assertEqual(merge_base(DIAMOND, "A2", "M"), "A2")
        self.assertEqual(merge_base(DIAMOND, "B2", "M"), "B2")

    def test_same_commit(self):
        self.assertEqual(merge_base(DIAMOND, "A", "A"), "A")
        self.assertEqual(merge_base(DIAMOND, "O", "O"), "O")

    def test_unrelated_roots_return_none(self):
        graph = {"x": [], "x1": ["x"], "y": [], "y1": ["y"]}
        self.assertIsNone(merge_base(graph, "x1", "y1"))
        self.assertIsNone(merge_base(graph, "x", "y"))

    def test_criss_cross_tie_break_smallest_id(self):
        # a1 and b1 are both "best" common ancestors (neither is an
        # ancestor of the other); equal depth -> smallest id wins.
        graph = {
            "O": [],
            "a1": ["O"],
            "b1": ["O"],
            "a2": ["a1", "b1"],
            "b2": ["b1", "a1"],
            "a3": ["a2"],
            "b3": ["b2"],
        }
        self.assertEqual(merge_base(graph, "a3", "b3"), "a1")

    def test_criss_cross_greatest_depth_wins_over_lexicographic(self):
        # Best candidates are z2 (depth 2) and a1 (depth 1).
        # Greatest depth must win even though "a1" < "z2".
        graph = {
            "O": [],
            "z1": ["O"],
            "z2": ["z1"],
            "a1": ["O"],
            "m1": ["z2", "a1"],
            "m2": ["a1", "z2"],
            "d1": ["m1"],
            "d2": ["m2"],
        }
        self.assertEqual(merge_base(graph, "d1", "d2"), "z2")


class TestRebasePlan(unittest.TestCase):
    def test_excludes_onto_side_commits(self):
        plan = rebase_plan(REBASE_GRAPH, "f2", "m2")
        self.assertEqual(set(plan), {"f1", "f2"})
        self.assertNotIn("m1", plan)
        self.assertNotIn("m2", plan)
        self.assertNotIn("O", plan)

    def test_parents_before_children(self):
        plan = rebase_plan(REBASE_GRAPH, "f2", "m2")
        self.assertLess(plan.index("f1"), plan.index("f2"))

    def test_empty_when_tip_already_ancestor_of_onto(self):
        self.assertEqual(rebase_plan(REBASE_GRAPH, "m1", "m2"), [])
        self.assertEqual(rebase_plan(REBASE_GRAPH, "O", "m2"), [])
        self.assertEqual(rebase_plan(REBASE_GRAPH, "f2", "f2"), [])

    def test_deterministic_kahn_tie_break_sorted_ids(self):
        # "b" deliberately precedes "a" in the dict; the plan must
        # still prefer the smaller id when both are ready.
        graph = {
            "O": [],
            "onto1": ["O"],
            "b": ["O"],
            "a": ["O"],
            "c": ["a", "b"],
        }
        self.assertEqual(rebase_plan(graph, "c", "onto1"), ["a", "b", "c"])

    def test_partial_rebase_only_strictly_new_commits(self):
        # Rebasing f2 onto f1 replays only f2 itself.
        self.assertEqual(rebase_plan(REBASE_GRAPH, "f2", "f1"), ["f2"])


class TestApplyRebase(unittest.TestCase):
    def test_new_ids_and_linear_parent_chain(self):
        new_graph, new_tip = apply_rebase(REBASE_GRAPH, "f2", "m2")
        self.assertEqual(new_tip, "f2-rebased")
        self.assertEqual(new_graph["f1-rebased"], ["m2"])
        self.assertEqual(new_graph["f2-rebased"], ["f1-rebased"])

    def test_non_plan_commits_unchanged(self):
        new_graph, _ = apply_rebase(REBASE_GRAPH, "f2", "m2")
        for node in ("O", "m1", "m2", "f1", "f2"):
            self.assertEqual(new_graph[node], REBASE_GRAPH[node])

    def test_original_graph_unmodified(self):
        original = {k: list(v) for k, v in REBASE_GRAPH.items()}
        apply_rebase(REBASE_GRAPH, "f2", "m2")
        self.assertEqual(REBASE_GRAPH, original)

    def test_custom_suffix(self):
        new_graph, new_tip = apply_rebase(REBASE_GRAPH, "f2", "m2", suffix="-v2")
        self.assertEqual(new_tip, "f2-v2")
        self.assertEqual(new_graph["f1-v2"], ["m2"])
        self.assertEqual(new_graph["f2-v2"], ["f1-v2"])

    def test_empty_plan_returns_onto_and_equal_copy(self):
        new_graph, new_tip = apply_rebase(REBASE_GRAPH, "m1", "m2")
        self.assertEqual(new_tip, "m2")
        self.assertEqual(new_graph, REBASE_GRAPH)
        self.assertIsNot(new_graph, REBASE_GRAPH)
        # Mutating the copy must not leak into the original.
        new_graph["m2"].append("junk")
        self.assertEqual(REBASE_GRAPH["m2"], ["m1"])


class TestBisectFirstBad(unittest.TestCase):
    def test_exact_first_bad_index(self):
        items = list(range(10))
        for first in range(10):
            self.assertEqual(
                bisect_first_bad(items, lambda i, f=first: i >= f), first
            )

    def test_none_bad(self):
        self.assertIsNone(bisect_first_bad(list(range(5)), lambda i: False))

    def test_all_bad(self):
        self.assertEqual(bisect_first_bad(list(range(5)), lambda i: True), 0)

    def test_empty(self):
        self.assertIsNone(bisect_first_bad([], lambda i: True))

    def test_single_element(self):
        self.assertEqual(bisect_first_bad(["x"], lambda i: True), 0)
        self.assertIsNone(bisect_first_bad(["x"], lambda i: False))

    def test_call_count_bound(self):
        for n in (1, 2, 3, 7, 8, 9, 16, 100, 128):
            bound = math.ceil(math.log2(n)) + 2
            for first in (0, n // 2, n - 1, n):  # n == none bad
                calls = []

                def is_bad(i, f=first, calls=calls):
                    calls.append(i)
                    return i >= f

                idx = bisect_first_bad(list(range(n)), is_bad)
                self.assertEqual(idx, None if first >= n else first)
                self.assertLessEqual(
                    len(calls),
                    bound,
                    f"n={n} first_bad={first}: {len(calls)} calls > {bound}",
                )


class TestBisectCommits(unittest.TestCase):
    # O -> c1 -> c2 (good)
    #   main:    a1 -> a2            (good)
    #   feature: f1 -> f2            (f1 introduces the bug)
    #   M merges a2 and f2           (bad tip)
    # Ids are chosen so the deterministic topological linearisation is
    # [a1, a2, f1, f2, M], i.e. good* bad* -- the invariant bisect
    # relies on.
    GRAPH = {
        "O": [],
        "c1": ["O"],
        "c2": ["c1"],
        "a1": ["c2"],
        "a2": ["a1"],
        "f1": ["c2"],
        "f2": ["f1"],
        "M": ["a2", "f2"],
    }

    def test_finds_planted_bad_on_branch(self):
        bad_set = {"f1", "f2", "M"}
        found = bisect_commits(
            self.GRAPH, "c2", "M", lambda c: c in bad_set
        )
        self.assertEqual(found, "f1")

    def test_linear_history(self):
        graph = {"c0": [], "c1": ["c0"], "c2": ["c1"], "c3": ["c2"], "c4": ["c3"]}
        found = bisect_commits(
            graph, "c0", "c4", lambda c: c in {"c2", "c3", "c4"}
        )
        self.assertEqual(found, "c2")

    def test_no_bad_in_range_returns_none(self):
        found = bisect_commits(self.GRAPH, "c2", "M", lambda c: False)
        self.assertIsNone(found)

    def test_first_commit_after_good_is_bad(self):
        graph = {"g": [], "b1": ["g"], "b2": ["b1"]}
        self.assertEqual(
            bisect_commits(graph, "g", "b2", lambda c: True), "b1"
        )


class TestReflog(unittest.TestCase):
    def test_record_and_seq_monotonic_from_zero(self):
        log = Reflog()
        log.record("main", None, "c1")
        log.record("main", "c1", "c2")
        log.record("feature", None, "f1")
        entries = log.entries()
        self.assertEqual(
            entries,
            [
                ReflogEntry(ref="main", old=None, new="c1", seq=0),
                ReflogEntry(ref="main", old="c1", new="c2", seq=1),
                ReflogEntry(ref="feature", old=None, new="f1", seq=2),
            ],
        )

    def test_entries_filtered_by_ref(self):
        log = Reflog()
        log.record("main", None, "c1")
        log.record("feature", None, "f1")
        log.record("main", "c1", "c2")
        self.assertEqual(
            [e.new for e in log.entries("main")], ["c1", "c2"]
        )
        self.assertEqual([e.new for e in log.entries("feature")], ["f1"])
        self.assertEqual(log.entries("missing"), [])

    def test_entries_returns_copies(self):
        log = Reflog()
        log.record("main", None, "c1")
        got = log.entries()
        got.clear()
        self.assertEqual(len(log.entries()), 1)

    def test_latest(self):
        log = Reflog()
        self.assertIsNone(log.latest("main"))
        log.record("main", None, "c1")
        log.record("feature", None, "f1")
        log.record("main", "c1", "c2")
        self.assertEqual(log.latest("main"), "c2")
        self.assertEqual(log.latest("feature"), "f1")
        self.assertIsNone(log.latest("missing"))


class TestRecoverable(unittest.TestCase):
    GRAPH = {
        "O": [],
        "c1": ["O"],
        "c2": ["c1"],
        "c3": ["c2"],
    }

    def test_finds_dangling_after_reset(self):
        log = Reflog()
        log.record("main", None, "c1")
        log.record("main", "c1", "c2")
        log.record("main", "c2", "c3")
        log.record("main", "c3", "c1")  # simulated `reset --hard c1`
        rec = log.recoverable(self.GRAPH, {"main": "c1"})
        self.assertEqual(rec, {"c2", "c3"})

    def test_excludes_commits_reachable_from_refs(self):
        log = Reflog()
        log.record("main", None, "c3")
        rec = log.recoverable(self.GRAPH, {"main": "c2"})
        self.assertEqual(rec, {"c3"})
        self.assertNotIn("c1", rec)
        self.assertNotIn("O", rec)

    def test_nothing_recoverable_when_ref_points_at_tip(self):
        log = Reflog()
        log.record("main", None, "c1")
        log.record("main", "c1", "c3")
        self.assertEqual(
            log.recoverable(self.GRAPH, {"main": "c3", "other": "c1"}),
            set(),
        )

    def test_empty_reflog_recovers_nothing(self):
        self.assertEqual(Reflog().recoverable(self.GRAPH, {"main": "c1"}), set())


if __name__ == "__main__":
    unittest.main()
