import unittest

from profiling import (
    combine_profiles,
    differential,
    find_improvements,
    find_regressions,
    hotspots,
    inclusive_counts,
    parse_folded,
    self_counts,
    to_folded,
    total_samples,
)

TEXT = """\
# sampled stacks
main;request;handler;db_query 120
main;request;handler;cache_hit 30
main;request;other 50

main;startup 10
main;request;handler;db_query 5
"""


class TestParse(unittest.TestCase):
    def test_parse_aggregates_duplicates(self):
        profile = parse_folded(TEXT)
        self.assertEqual(profile[("main", "request", "handler", "db_query")], 125)
        self.assertEqual(profile[("main", "startup")], 10)
        self.assertEqual(total_samples(profile), 215)

    def test_empty_and_comments_only(self):
        self.assertEqual(parse_folded(""), {})
        self.assertEqual(parse_folded("\n# nothing here\n\n"), {})

    def test_frame_names_with_spaces(self):
        profile = parse_folded("main;do work (inline);leaf fn 7\n")
        self.assertEqual(profile[("main", "do work (inline)", "leaf fn")], 7)

    def test_malformed_lines(self):
        bad = [
            "main;request\n",  # missing count
            "main;request lots\n",  # non-integer count
            "main;request 0\n",
            "main;request -3\n",
            "main;;request 5\n",  # empty frame
            ";main 5\n",
            "main; 5\n",
        ]
        for text in bad:
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse_folded(text)

    def test_to_folded_roundtrip_and_sorted_validation(self):
        profile = parse_folded(TEXT)
        rendered = to_folded(profile)
        expected = (
            "main;request;handler;cache_hit 30\n"
            "main;request;handler;db_query 125\n"
            "main;request;other 50\n"
            "main;startup 10\n"
        )
        self.assertEqual(rendered, expected)
        self.assertEqual(parse_folded(rendered), profile)
        self.assertEqual(to_folded({}), "")
        for bad in (
            {(): 5},
            {("main",): 0},
            {("   ",): 5},
            {("a;b", "c"): 5},
            {("a\nb",): 5},
            {("main",): True},
            {("main",): 1.5},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    to_folded(bad)


class TestAttribution(unittest.TestCase):
    def setUp(self):
        self.profile = parse_folded(TEXT)

    def test_inclusive_counts(self):
        inc = inclusive_counts(self.profile)
        self.assertEqual(inc[("main",)], 215)
        self.assertEqual(inc[("main", "request")], 205)
        self.assertEqual(inc[("main", "request", "handler")], 155)
        self.assertEqual(inc[("main", "request", "handler", "db_query")], 125)

    def test_self_counts_is_leaf_copy(self):
        self.assertEqual(self_counts(self.profile), self.profile)
        self.assertIsNot(self_counts(self.profile), self.profile)

    def test_combine_and_prefix_vs_leaf_distinction(self):
        a = {("main", "req"): 20, ("main", "req", "db"): 80}
        b = {("main", "req"): 5, ("main", "gc"): 15}
        a_before = dict(a)
        b_before = dict(b)
        combined = combine_profiles(a, b)
        self.assertEqual(a, a_before)
        self.assertEqual(b, b_before)
        self.assertEqual(combined[("main", "req")], 25)
        self.assertEqual(combined[("main", "req", "db")], 80)
        self.assertEqual(total_samples(combined), 120)
        inc = inclusive_counts(a)
        slf = self_counts(a)
        self.assertEqual(inc[("main", "req")], 100)
        self.assertEqual(slf[("main", "req")], 20)
        with self.assertRaises(ValueError):
            total_samples({("main",): -5})

    def test_hotspots_self_ranking_and_tie_breaking(self):
        tied = {("main", "z"): 50, ("main", "a"): 50}
        ranked = hotspots(tied, top_n=2)
        self.assertEqual([r.path for r in ranked], [("main", "a"), ("main", "z")])
        spots = hotspots(self.profile, top_n=2)
        self.assertEqual(spots[0].path, ("main", "request", "handler", "db_query"))
        self.assertAlmostEqual(spots[0].percent, 125 / 215 * 100)
        self.assertEqual(spots[1].samples, 50)

    def test_hotspots_inclusive_root_is_100_percent(self):
        spots = hotspots(self.profile, top_n=1, by="inclusive")
        self.assertEqual(spots[0].path, ("main",))
        self.assertEqual(spots[0].percent, 100.0)

    def test_hotspots_validation_and_edges(self):
        self.assertEqual(hotspots({}, top_n=5), [])
        self.assertEqual(hotspots(self.profile, top_n=0), [])
        with self.assertRaises(ValueError):
            hotspots(self.profile, by="total")
        with self.assertRaises(ValueError):
            hotspots(self.profile, top_n=-1)


BASELINE = {
    ("main", "request", "handler"): 800,
    ("main", "request", "cache"): 200,
}
# Candidate serves 2x traffic overall, but a NEW db path appears and cache shrinks.
CANDIDATE = {
    ("main", "request", "handler"): 800,
    ("main", "request", "cache"): 100,
    ("main", "request", "db_query"): 1100,
}


class TestDifferential(unittest.TestCase):
    def test_new_hot_path_is_top_regression(self):
        regressions = find_regressions(BASELINE, CANDIDATE)
        top = regressions[0]
        self.assertEqual(top.path, ("main", "request", "db_query"))
        self.assertEqual(top.baseline_samples, 0)
        self.assertEqual(top.candidate_samples, 1100)
        self.assertAlmostEqual(top.delta_percent_points, 55.0)

    def test_traffic_doubling_alone_is_not_a_regression(self):
        doubled = {path: count * 2 for path, count in BASELINE.items()}
        self.assertEqual(find_regressions(BASELINE, doubled), [])
        self.assertEqual(find_improvements(BASELINE, doubled), [])
        for entry in differential(BASELINE, doubled):
            self.assertAlmostEqual(entry.delta_percent_points, 0.0)

    def test_improvements_ranked(self):
        improvements = find_improvements(BASELINE, CANDIDATE)
        self.assertTrue(improvements)
        # handler share: 80% -> 40% (-40pts); cache share: 20% -> 5% (-15pts).
        self.assertEqual(improvements[0].path, ("main", "request", "handler"))
        self.assertAlmostEqual(improvements[0].delta_percent_points, -40.0)
        self.assertEqual(improvements[1].path, ("main", "request", "cache"))
        self.assertAlmostEqual(improvements[1].delta_percent_points, -15.0)

    def test_threshold_top_n_and_vanished_paths(self):
        self.assertEqual(
            find_regressions(BASELINE, CANDIDATE, min_delta_percent_points=60.0), []
        )
        self.assertEqual(find_regressions(BASELINE, CANDIDATE, top_n=0), [])
        self.assertEqual(
            find_improvements(BASELINE, CANDIDATE, min_delta_percent_points=20.0),
            [find_improvements(BASELINE, CANDIDATE)[0]],
        )
        self.assertEqual(find_improvements(BASELINE, CANDIDATE, top_n=0), [])
        with self.assertRaises(ValueError):
            find_regressions(BASELINE, CANDIDATE, top_n=-1)
        with self.assertRaises(ValueError):
            find_improvements(BASELINE, CANDIDATE, top_n=-1)
        with self.assertRaises(ValueError):
            find_regressions(BASELINE, CANDIDATE, min_delta_percent_points=-1.0)
        with self.assertRaises(ValueError):
            find_improvements(BASELINE, CANDIDATE, min_delta_percent_points=-1.0)

        # Vanished path (candidate_samples == 0) shows full negative delta.
        cand_no_cache = {("main", "request", "handler"): 1000}
        imps = find_improvements(BASELINE, cand_no_cache)
        self.assertEqual(imps[0].path, ("main", "request", "cache"))
        self.assertEqual(imps[0].candidate_samples, 0)
        self.assertAlmostEqual(imps[0].delta_percent_points, -20.0)

    def test_differential_covers_union_and_sorts(self):
        entries = differential(BASELINE, CANDIDATE)
        paths = {e.path for e in entries}
        self.assertIn(("main", "request", "db_query"), paths)
        self.assertIn(("main",), paths)
        magnitudes = [abs(e.delta_percent_points) for e in entries]
        self.assertEqual(magnitudes, sorted(magnitudes, reverse=True))

    def test_empty_side_rejected(self):
        with self.assertRaises(ValueError):
            differential({}, CANDIDATE)
        with self.assertRaises(ValueError):
            differential(BASELINE, {})


if __name__ == "__main__":
    unittest.main()
