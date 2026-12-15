import hashlib
import unittest

from release import (
    ConventionalCommit,
    MergeQueueResult,
    artifact_digest,
    build_manifest,
    generate_changelog,
    next_version,
    parse_conventional_commit,
    parse_version,
    semver_bump,
    simulate_merge_queue,
    verify_manifest,
)


def commit(type_, scope=None, breaking=False, description="did a thing", body=""):
    return ConventionalCommit(
        type=type_, scope=scope, breaking=breaking,
        description=description, body=body,
    )


class TestParseConventionalCommit(unittest.TestCase):
    def test_simple_feat(self):
        c = parse_conventional_commit("feat: add login")
        self.assertEqual(c, ConventionalCommit("feat", None, False, "add login", ""))

    def test_scope(self):
        c = parse_conventional_commit("feat(api): add token endpoint")
        self.assertEqual(c.type, "feat")
        self.assertEqual(c.scope, "api")
        self.assertFalse(c.breaking)
        self.assertEqual(c.description, "add token endpoint")

    def test_bang_with_scope_is_breaking(self):
        c = parse_conventional_commit("feat(api)!: drop v1 token")
        self.assertEqual(c.scope, "api")
        self.assertTrue(c.breaking)

    def test_bang_without_scope_is_breaking(self):
        c = parse_conventional_commit("feat!: remove legacy mode")
        self.assertIsNone(c.scope)
        self.assertTrue(c.breaking)

    def test_breaking_change_footer_in_body(self):
        c = parse_conventional_commit(
            "fix: correct config loading\n\n"
            "Details here.\n\n"
            "BREAKING CHANGE: config file renamed"
        )
        self.assertTrue(c.breaking)
        self.assertEqual(c.type, "fix")
        self.assertEqual(
            c.body,
            "Details here.\n\nBREAKING CHANGE: config file renamed",
        )

    def test_body_without_breaking_footer(self):
        c = parse_conventional_commit("docs: explain retries\n\nLonger explanation.")
        self.assertFalse(c.breaking)
        self.assertEqual(c.body, "Longer explanation.")

    def test_refactor_with_scope(self):
        c = parse_conventional_commit("refactor(core): split parser")
        self.assertEqual((c.type, c.scope, c.breaking), ("refactor", "core", False))

    def test_invalid_messages_raise_value_error(self):
        invalid = [
            "",
            "Feat: add login",
            "FEAT: add login",
            "feat add login",
            "feat:",
            "feat: ",
            ": no type",
            "123: numeric type",
            "feat(): empty scope",
            "feat(scope: missing close paren",
            "feat(scope):",
            "add login",
        ]
        for message in invalid:
            with self.subTest(message=message):
                with self.assertRaises(ValueError):
                    parse_conventional_commit(message)


class TestSemverBump(unittest.TestCase):
    def test_breaking_beats_feat(self):
        self.assertEqual(
            semver_bump([commit("feat"), commit("fix", breaking=True)]),
            "major",
        )

    def test_breaking_any_type(self):
        self.assertEqual(semver_bump([commit("docs", breaking=True)]), "major")
        self.assertEqual(semver_bump([commit("chore", breaking=True)]), "major")

    def test_feat_is_minor(self):
        self.assertEqual(semver_bump([commit("feat"), commit("fix")]), "minor")

    def test_fix_perf_revert_are_patch(self):
        for type_ in ("fix", "perf", "revert"):
            with self.subTest(type=type_):
                self.assertEqual(semver_bump([commit(type_)]), "patch")

    def test_fix_beats_docs(self):
        self.assertEqual(
            semver_bump([commit("docs"), commit("fix")]), "patch"
        )

    def test_docs_only_is_none(self):
        self.assertEqual(
            semver_bump([commit("docs"), commit("chore"), commit("refactor")]),
            "none",
        )

    def test_empty_is_none(self):
        self.assertEqual(semver_bump([]), "none")

    def test_accepts_generator(self):
        self.assertEqual(semver_bump(iter([commit("feat")])), "minor")


class TestVersions(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(parse_version("1.2.3"), (1, 2, 3))
        self.assertEqual(parse_version("0.0.0"), (0, 0, 0))
        self.assertEqual(parse_version("10.20.30"), (10, 20, 30))

    def test_parse_version_invalid(self):
        for v in ("", "1.2", "1.2.3.4", "v1.2.3", "1.2.x", "1..3", "-1.2.3", "1.2.3 ", " 1.2.3"):
            with self.subTest(v=v):
                with self.assertRaises(ValueError):
                    parse_version(v)

    def test_next_version_transitions(self):
        self.assertEqual(next_version("1.2.3", "major"), "2.0.0")
        self.assertEqual(next_version("1.2.3", "minor"), "1.3.0")
        self.assertEqual(next_version("1.2.3", "patch"), "1.2.4")
        self.assertEqual(next_version("1.2.3", "none"), "1.2.3")
        self.assertEqual(next_version("0.9.9", "major"), "1.0.0")
        self.assertEqual(next_version("0.9.9", "minor"), "0.10.0")

    def test_next_version_invalid(self):
        with self.assertRaises(ValueError):
            next_version("1.2.3", "huge")
        with self.assertRaises(ValueError):
            next_version("1.2.3", "")
        with self.assertRaises(ValueError):
            next_version("1.2", "patch")
        with self.assertRaises(ValueError):
            next_version("v1.2.3", "none")


class TestChangelog(unittest.TestCase):
    def test_exact_contents_and_order(self):
        commits = [
            commit("feat", "api", True, "drop v1 API"),
            commit("fix", None, True, "remove legacy flag"),
            commit("feat", "ui", False, "add dark mode"),
            commit("feat", None, False, "add export"),
            commit("fix", "core", False, "correct off-by-one"),
            commit("perf", "db", False, "speed up query"),
            commit("docs", "readme", False, "fix typo"),
            commit("chore", None, False, "update deps"),
        ]
        rendered = generate_changelog("2.0.0", commits, date="2026-01-15")
        expected = (
            "# 2.0.0 (2026-01-15)\n"
            "\n"
            "### Breaking Changes\n"
            "\n"
            "- **api:** drop v1 API\n"
            "- remove legacy flag\n"
            "\n"
            "### Features\n"
            "\n"
            "- **ui:** add dark mode\n"
            "- add export\n"
            "\n"
            "### Fixes\n"
            "\n"
            "- **core:** correct off-by-one\n"
            "- **db:** speed up query\n"
            "\n"
            "### Other Changes\n"
            "\n"
            "- **readme:** fix typo\n"
            "- update deps\n"
        )
        self.assertEqual(rendered, expected)

    def test_breaking_commit_appears_only_under_breaking(self):
        rendered = generate_changelog(
            "1.0.0", [commit("feat", "api", True, "drop v1 API")]
        )
        self.assertEqual(rendered.count("drop v1 API"), 1)
        self.assertIn("### Breaking Changes", rendered)
        self.assertNotIn("### Features", rendered)

    def test_empty_sections_omitted(self):
        rendered = generate_changelog("1.0.1", [commit("docs", None, False, "tweak wording")])
        self.assertEqual(
            rendered,
            "# 1.0.1\n\n### Other Changes\n\n- tweak wording\n",
        )

    def test_no_date_no_parentheses(self):
        rendered = generate_changelog("1.3.0", [commit("feat", description="new thing")])
        self.assertTrue(rendered.startswith("# 1.3.0\n"))
        self.assertNotIn("(2026", rendered)

    def test_no_commits_is_header_only_with_newline(self):
        self.assertEqual(generate_changelog("1.0.0", []), "# 1.0.0\n")
        self.assertEqual(
            generate_changelog("1.0.0", [], date="2026-01-01"),
            "# 1.0.0 (2026-01-01)\n",
        )

    def test_fix_and_perf_under_fixes_revert_under_other(self):
        commits = [
            commit("revert", description="revert bad change"),
            commit("perf", description="faster loop"),
            commit("fix", description="stop crash"),
        ]
        rendered = generate_changelog("1.0.1", commits)
        fixes_section = rendered.split("### Fixes")[1].split("### Other Changes")[0]
        self.assertIn("- faster loop", fixes_section)
        self.assertIn("- stop crash", fixes_section)
        self.assertNotIn("revert bad change", fixes_section)
        self.assertIn("- revert bad change", rendered.split("### Other Changes")[1])


class TestMergeQueue(unittest.TestCase):
    def test_all_good_single_batch_per_chunk(self):
        pending = [f"c{i}" for i in range(12)]
        result = simulate_merge_queue(pending, lambda batch: True, batch_size=5)
        self.assertEqual(result.merged, tuple(pending))
        self.assertEqual(result.rejected, ())
        self.assertEqual(result.batches_tested, 3)  # ceil(12/5)

    def test_all_good_batch_counts(self):
        for n, expected in ((0, 0), (1, 1), (5, 1), (6, 2), (10, 2)):
            with self.subTest(n=n):
                pending = [f"c{i}" for i in range(n)]
                result = simulate_merge_queue(pending, lambda b: True, batch_size=5)
                self.assertEqual(result.batches_tested, expected)
                self.assertEqual(result.merged, tuple(pending))

    def test_default_batch_size_is_five(self):
        pending = [f"c{i}" for i in range(6)]
        result = simulate_merge_queue(pending, lambda b: True)
        self.assertEqual(result.batches_tested, 2)

    def test_one_bad_in_batch_of_five_isolated(self):
        pending = ["a", "b", "BAD", "d", "e"]
        result = simulate_merge_queue(
            pending, lambda batch: "BAD" not in batch, batch_size=5
        )
        self.assertEqual(result.merged, ("a", "b", "d", "e"))
        self.assertEqual(result.rejected, ("BAD",))
        self.assertGreater(result.batches_tested, 1)
        self.assertEqual(result.batches_tested, 5)

    def test_first_commit_bad(self):
        pending = ["BAD", "b", "c", "d", "e"]
        result = simulate_merge_queue(
            pending, lambda batch: "BAD" not in batch, batch_size=5
        )
        self.assertEqual(result.merged, ("b", "c", "d", "e"))
        self.assertEqual(result.rejected, ("BAD",))
        self.assertEqual(result.batches_tested, 5)

    def test_empty_pending(self):
        result = simulate_merge_queue([], lambda b: True)
        self.assertEqual(
            result,
            MergeQueueResult(merged=(), rejected=(), batches_tested=0),
        )

    def test_two_bad_commits_both_rejected_order_preserved(self):
        pending = ["a", "BAD1", "c", "BAD2", "e", "f"]
        result = simulate_merge_queue(
            pending,
            lambda batch: not ({"BAD1", "BAD2"} & set(batch)),
            batch_size=6,
        )
        self.assertEqual(result.merged, ("a", "c", "e", "f"))
        self.assertEqual(result.rejected, ("BAD1", "BAD2"))
        self.assertLessEqual(result.batches_tested, 20)

    def test_bad_in_second_batch_first_batch_untouched(self):
        pending = ["a", "b", "c", "d", "e", "BAD"]
        result = simulate_merge_queue(
            pending, lambda batch: "BAD" not in batch, batch_size=5
        )
        self.assertEqual(result.merged, ("a", "b", "c", "d", "e"))
        self.assertEqual(result.rejected, ("BAD",))

    def test_invalid_batch_size(self):
        calls = []

        def passes(batch):
            calls.append(batch)
            return True

        for size in (0, -1):
            with self.subTest(size=size):
                with self.assertRaises(ValueError):
                    simulate_merge_queue(["a"], passes, batch_size=size)
        self.assertEqual(calls, [])


class TestManifest(unittest.TestCase):
    def test_empty_digest_known_vector(self):
        self.assertEqual(
            artifact_digest(b""),
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        )

    def test_digest_matches_hashlib(self):
        data = b"release artifact bytes"
        self.assertEqual(artifact_digest(data), hashlib.sha256(data).hexdigest())

    def test_build_manifest_sorted_and_deterministic(self):
        artifacts = {"b.bin": b"two", "a.bin": b"one", "c.bin": b"three"}
        reversed_artifacts = dict(reversed(list(artifacts.items())))
        manifest = build_manifest(artifacts)
        self.assertEqual(list(manifest.keys()), ["a.bin", "b.bin", "c.bin"])
        self.assertEqual(manifest, build_manifest(reversed_artifacts))
        self.assertEqual(manifest["a.bin"], artifact_digest(b"one"))

    def test_verify_manifest_true(self):
        artifacts = {"a.bin": b"one", "b.bin": b"two"}
        self.assertTrue(verify_manifest(build_manifest(artifacts), artifacts))

    def test_verify_manifest_tamper_detection(self):
        artifacts = {"a.bin": b"one", "b.bin": b"two"}
        manifest = build_manifest(artifacts)
        tampered = {"a.bin": b"one", "b.bin": b"evil"}
        self.assertFalse(verify_manifest(manifest, tampered))

    def test_verify_manifest_key_mismatch(self):
        artifacts = {"a.bin": b"one", "b.bin": b"two"}
        manifest = build_manifest(artifacts)
        self.assertFalse(verify_manifest(manifest, {"a.bin": b"one"}))
        extra = dict(artifacts, **{"c.bin": b"three"})
        self.assertFalse(verify_manifest(manifest, extra))
        self.assertFalse(verify_manifest({}, artifacts))
        self.assertTrue(verify_manifest({}, {}))


if __name__ == "__main__":
    unittest.main()
