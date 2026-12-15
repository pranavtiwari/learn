"""Tests for lesson 01-05: mydiff (DP edit distance & Myers diff)."""

import random
import unittest

from mydiff import apply_diff, edit_distance, myers_diff, unified_diff


def brute_lcs_len(a, b):
    """Independent full-table LCS oracle used only by these tests."""
    dp = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i, x in enumerate(a, start=1):
        for j, y in enumerate(b, start=1):
            if x == y:
                dp[i][j] = dp[i - 1][j - 1] + 1
            else:
                dp[i][j] = max(dp[i - 1][j], dp[i][j - 1])
    return dp[len(a)][len(b)]


class EditDistanceTests(unittest.TestCase):
    def test_known_small_cases(self):
        self.assertEqual(edit_distance([], []), 0)
        self.assertEqual(edit_distance([], ""), 0)
        self.assertEqual(edit_distance("abc", "abc"), 0)
        # Indel distance: substitute = delete + insert, so cost 2.
        self.assertEqual(edit_distance("abc", "axc"), 2)
        self.assertEqual(edit_distance("abc", ""), 3)
        self.assertEqual(edit_distance("", "ab"), 2)
        # LCS("kitten", "sitting") = "ittn" (length 4), so indel
        # distance = 6 + 7 - 2*4 = 5 (not the unit-substitution 3).
        self.assertEqual(edit_distance("kitten", "sitting"), 5)

    def test_generic_sequences(self):
        self.assertEqual(edit_distance([1, 2, 3], [1, 9, 3]), 2)
        self.assertEqual(edit_distance((1, 2), (2, 1)), 2)


class MyersDiffTests(unittest.TestCase):
    def test_identical_all_keep(self):
        self.assertEqual(
            myers_diff([1, 2, 3], [1, 2, 3]),
            [("keep", 1), ("keep", 2), ("keep", 3)],
        )
        self.assertEqual(myers_diff([], []), [])
        self.assertEqual(myers_diff("ab", "ab"), [("keep", "a"), ("keep", "b")])

    def test_pure_insert_and_delete(self):
        self.assertEqual(
            myers_diff([], ["x", "y"]),
            [("insert", "x"), ("insert", "y")],
        )
        self.assertEqual(
            myers_diff(["x", "y"], []),
            [("delete", "x"), ("delete", "y")],
        )

    def test_simple_substitution(self):
        ops = myers_diff("abc", "axc")
        self.assertEqual(apply_diff(list("abc"), ops), list("axc"))
        self.assertEqual(sum(1 for op, _ in ops if op == "keep"), 2)
        self.assertEqual(sum(1 for op, _ in ops if op != "keep"), 2)

    def test_randomized_consistency(self):
        rng = random.Random(42)
        for _ in range(200):
            a = [rng.choice("abc") for _ in range(rng.randrange(0, 9))]
            b = [rng.choice("abc") for _ in range(rng.randrange(0, 9))]
            ops = myers_diff(a, b)
            self.assertEqual(apply_diff(a, ops), b)
            keeps = sum(1 for op, _ in ops if op == "keep")
            edits = sum(1 for op, _ in ops if op != "keep")
            self.assertEqual(keeps, brute_lcs_len(a, b))
            self.assertEqual(edits, edit_distance(a, b))
            self.assertEqual(edits, len(a) + len(b) - 2 * brute_lcs_len(a, b))


class ApplyDiffTests(unittest.TestCase):
    def test_valid_script(self):
        ops = [("keep", "a"), ("delete", "b"), ("insert", "x"), ("keep", "c")]
        self.assertEqual(apply_diff(["a", "b", "c"], ops), ["a", "x", "c"])

    def test_keep_mismatch_raises(self):
        with self.assertRaises(ValueError):
            apply_diff(["a", "b"], [("keep", "z"), ("keep", "b")])

    def test_delete_mismatch_raises(self):
        with self.assertRaises(ValueError):
            apply_diff(["a", "b"], [("delete", "z"), ("keep", "b")])

    def test_leftover_input_raises(self):
        with self.assertRaises(ValueError):
            apply_diff(["a", "b"], [("keep", "a")])

    def test_past_end_raises(self):
        with self.assertRaises(ValueError):
            apply_diff(["a"], [("keep", "a"), ("delete", "a")])

    def test_unknown_op_raises(self):
        with self.assertRaises(ValueError):
            apply_diff(["a"], [("frobnicate", "a")])


class UnifiedDiffTests(unittest.TestCase):
    # Expected strings below were produced by the reference solution
    # and then hand-checked against Git hunk semantics:
    #   * "-start,len" counts lines taken from the old file in the
    #     hunk, "+start,len" lines from the new file; start is the
    #     1-based first line, except a 0-length range starts at the
    #     line before the range (insertion into an empty file: -0,0).
    #   * ",len" is omitted exactly when len == 1.
    #   * context is clipped at file edges; hunks merge when the
    #     unchanged gap between changes is <= 2*context.

    def test_identical_returns_empty(self):
        self.assertEqual(unified_diff(["a", "b"], ["a", "b"]), "")
        self.assertEqual(unified_diff([], []), "")

    def test_single_line_change_with_context_clipping(self):
        a = ["alpha", "beta", "gamma", "delta", "epsilon"]
        b = ["alpha", "beta", "GAMMA", "delta", "epsilon"]
        # context=1: hunk covers old/new lines 2..4 (beta..delta);
        # alpha (line 1) and epsilon (line 5) fall outside.
        expected = (
            "--- old.txt\n"
            "+++ new.txt\n"
            "@@ -2,3 +2,3 @@\n"
            " beta\n"
            "-gamma\n"
            "+GAMMA\n"
            " delta\n"
        )
        self.assertEqual(
            unified_diff(a, b, context=1, fromfile="old.txt", tofile="new.txt"),
            expected,
        )

    def test_context_clipped_at_end_of_file(self):
        a = ["a", "b", "c", "d"]
        b = ["a", "b", "c", "D"]
        # context=3 before the change is all there is; no lines
        # follow the change, so the hunk is lines 1..4 on both sides.
        expected = (
            "--- a\n"
            "+++ b\n"
            "@@ -1,4 +1,4 @@\n"
            " a\n"
            " b\n"
            " c\n"
            "-d\n"
            "+D\n"
        )
        self.assertEqual(unified_diff(a, b, context=3), expected)

    def test_len_one_omits_count(self):
        # One old line, one new line: "@@ -1 +1 @@", not "-1,1 +1,1".
        expected = "--- a\n+++ b\n@@ -1 +1 @@\n-only\n+changed\n"
        self.assertEqual(unified_diff(["only"], ["changed"]), expected)

    def test_insertion_only_hunk_counts(self):
        a = ["a", "b"]
        b = ["a", "X", "b"]
        # Old side contributes 2 lines (a, b), new side 3 (a, X, b).
        expected = (
            "--- a\n"
            "+++ b\n"
            "@@ -1,2 +1,3 @@\n"
            " a\n"
            "+X\n"
            " b\n"
        )
        self.assertEqual(unified_diff(a, b, context=3), expected)

    def test_insertion_into_empty_file_zero_range(self):
        # 0-length old range starts at line 0 (the line before);
        # 1-length new range omits ",1".
        expected = "--- a\n+++ b\n@@ -0,0 +1 @@\n+x\n"
        self.assertEqual(unified_diff([], ["x"]), expected)

    def test_far_apart_changes_produce_two_hunks(self):
        a = [f"line{i}" for i in range(1, 11)]
        b = list(a)
        b[1] = "LINE2"
        b[8] = "LINE9"
        # context=1: hunk 1 covers lines 1..3, hunk 2 lines 8..10;
        # the 5 unchanged lines between (4..8) exceed 2*context=2,
        # so the hunks stay separate.
        expected = (
            "--- a\n"
            "+++ b\n"
            "@@ -1,3 +1,3 @@\n"
            " line1\n"
            "-line2\n"
            "+LINE2\n"
            " line3\n"
            "@@ -8,3 +8,3 @@\n"
            " line8\n"
            "-line9\n"
            "+LINE9\n"
            " line10\n"
        )
        self.assertEqual(unified_diff(a, b, context=1), expected)

    def test_close_changes_merge_into_one_hunk(self):
        a = [f"line{i}" for i in range(1, 8)]
        b = list(a)
        b[1] = "LINE2"
        b[4] = "LINE5"
        # 2 unchanged lines (3, 4) between changes <= 2*context=4,
        # so one hunk: context reaches line 1 (clipped) before the
        # first change and lines 6, 7 after the second.
        expected = (
            "--- a\n"
            "+++ b\n"
            "@@ -1,7 +1,7 @@\n"
            " line1\n"
            "-line2\n"
            "+LINE2\n"
            " line3\n"
            " line4\n"
            "-line5\n"
            "+LINE5\n"
            " line6\n"
            " line7\n"
        )
        self.assertEqual(unified_diff(a, b, context=2), expected)


if __name__ == "__main__":
    unittest.main()
