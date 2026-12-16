from __future__ import annotations

import unittest

from context_pack import (
    CodeSlice,
    RuleDocument,
    RuleScope,
    TaskSpec,
    audit_task_spec,
    estimate_tokens,
    merge_repo_rules,
    pack_context,
    slice_file_lines,
)


class TestRepoRuleMerging(unittest.TestCase):
    def test_precedence_global_workspace_scoped(self) -> None:
        rules = [
            RuleDocument(
                rule_id="scoped-py",
                scope=RuleScope.SCOPED,
                source_path=".gemini/rules/python.md",
                globs=("**/*.py",),
                directives={"typing": "strict", "test_cmd": "python3 -m unittest"},
                instructions=("Use frozen dataclasses.",),
            ),
            RuleDocument(
                rule_id="global-default",
                scope=RuleScope.GLOBAL,
                source_path="~/.gemini/GEMINI.md",
                directives={"typing": "basic", "style": "concise"},
                instructions=("Keep diffs minimal.",),
            ),
            RuleDocument(
                rule_id="workspace-agents",
                scope=RuleScope.WORKSPACE,
                source_path="AGENTS.md",
                directives={"typing": "annotations", "deps": "stdlib-only"},
                instructions=("Keep diffs minimal.", "Never commit work/."),
            ),
            RuleDocument(
                rule_id="scoped-go",
                scope=RuleScope.SCOPED,
                source_path=".cursor/rules/go.mdc",
                globs=("*.go",),
                directives={"typing": "go-1.22"},
            ),
        ]

        merged = merge_repo_rules(rules, target_paths=["src/app.py"])
        self.assertEqual(
            [r.rule_id for r in merged.applied_rules],
            ["global-default", "workspace-agents", "scoped-py"],
        )
        self.assertEqual([r.rule_id for r in merged.ignored_rules], ["scoped-go"])
        self.assertEqual(
            merged.directives,
            {
                "typing": "strict",
                "style": "concise",
                "deps": "stdlib-only",
                "test_cmd": "python3 -m unittest",
            },
        )
        self.assertEqual(merged.sources_by_key["typing"], "scoped-py")
        self.assertEqual(merged.sources_by_key["deps"], "workspace-agents")
        self.assertEqual(
            merged.instructions,
            (
                "Keep diffs minimal.",
                "Never commit work/.",
                "Use frozen dataclasses.",
            ),
        )

    def test_scoped_priority_tie_breaker_and_no_targets(self) -> None:
        rules = [
            RuleDocument(
                rule_id="b-high",
                scope=RuleScope.SCOPED,
                source_path=".gemini/rules/b.md",
                globs=("*.py",),
                directives={"formatter": "ruff"},
                priority=10,
            ),
            RuleDocument(
                rule_id="a-low",
                scope=RuleScope.SCOPED,
                source_path=".gemini/rules/a.md",
                globs=("*.py",),
                directives={"formatter": "black"},
                priority=1,
            ),
        ]
        merged = merge_repo_rules(rules, target_paths=["./pkg/main.py"])
        self.assertEqual(merged.directives["formatter"], "ruff")
        self.assertEqual(merged.sources_by_key["formatter"], "b-high")

        no_targets = merge_repo_rules(rules, target_paths=[])
        self.assertEqual(no_targets.applied_rules, ())
        self.assertEqual(len(no_targets.ignored_rules), 2)


class TestContextPacking(unittest.TestCase):
    def test_estimate_tokens_and_line_slicing(self) -> None:
        self.assertEqual(estimate_tokens(""), 0)
        self.assertEqual(estimate_tokens("a"), 1)
        self.assertEqual(estimate_tokens("12345678"), 2)
        self.assertEqual(estimate_tokens("123456789"), 3)

        source = "\n".join(f"line {i}" for i in range(1, 21))
        sl = slice_file_lines("src/auth.py", source, 5, 8, modified=True)
        self.assertEqual(sl.start_line, 5)
        self.assertEqual(sl.end_line, 8)
        self.assertEqual(sl.content, "line 5\nline 6\nline 7\nline 8")
        self.assertTrue(sl.modified)

        clamped = slice_file_lines("src/auth.py", source, 18, 99)
        self.assertEqual(clamped.end_line, 20)

        with self.assertRaises(ValueError):
            slice_file_lines("src/auth.py", "", 1, 2)
        with self.assertRaises(ValueError):
            slice_file_lines("src/auth.py", source, 25, 30)

    def test_relevance_ranking_budget_and_non_redundancy(self) -> None:
        pinned = CodeSlice(
            path="AGENTS.md",
            start_line=1,
            end_line=10,
            content="Use stdlib only.",
            pinned=True,
        )
        mod_hit = CodeSlice(
            path="src/token_budget.py",
            start_line=10,
            end_line=30,
            content="def pack_tokens(budget): return budget",
            modified=True,
        )
        overlap_dup = CodeSlice(
            path="src/token_budget.py",
            start_line=20,
            end_line=40,
            content="def pack_tokens(budget): return budget\nextra",
            opened=True,
        )
        low_rel = CodeSlice(
            path="src/unrelated.py",
            start_line=1,
            end_line=5,
            content="x = 1",
        )
        too_big = CodeSlice(
            path="src/huge.py",
            start_line=1,
            end_line=200,
            content="pack_tokens " * 50,
            pinned=True,
        )

        pack = pack_context(
            [low_rel, overlap_dup, mod_hit, pinned, too_big],
            query="pack_tokens budget",
            max_tokens=20,
            active_paths=["src/token_budget.py"],
        )

        selected_paths = [(s.slice.path, s.slice.start_line) for s in pack.selected]
        self.assertEqual(
            selected_paths,
            [
                ("AGENTS.md", 1),
                ("src/token_budget.py", 10),
                ("src/unrelated.py", 1),
            ],
        )
        self.assertLessEqual(pack.total_tokens, 20)
        self.assertTrue(pack.pinned_overflow)
        dropped_starts = {(d.slice.path, d.slice.start_line) for d in pack.dropped}
        self.assertIn(("src/token_budget.py", 20), dropped_starts)
        self.assertIn(("src/huge.py", 1), dropped_starts)

    def test_invalid_budget_rejected(self) -> None:
        with self.assertRaises(ValueError):
            pack_context([], "query", max_tokens=0)


class TestTaskSpecAuditor(unittest.TestCase):
    def test_ready_spec_passes(self) -> None:
        spec = TaskSpec(
            title="Harden token packer",
            prompt="Update pack_context in src/context_pack.py to reject negative budgets and verify with unittest.",
            target_paths=("src/context_pack.py",),
            constraints=("Python 3.9+ stdlib only", "Preserve frozen dataclass signatures"),
            acceptance_checks=("python3 -m unittest tests/test_context_pack.py",),
        )
        rep = audit_task_spec(spec)
        self.assertTrue(rep.passed)
        self.assertEqual(rep.spec_quality, "ready")
        self.assertEqual(rep.issues, ())
        self.assertEqual(rep.score, 100)

    def test_ambiguous_prompt_flagged(self) -> None:
        spec = TaskSpec(
            title="Fix it",
            prompt="Please fix this thing and make it better",
        )
        rep = audit_task_spec(spec)
        self.assertFalse(rep.passed)
        self.assertEqual(rep.spec_quality, "ambiguous")
        for expected in (
            "missing-scope",
            "missing-acceptance-check",
            "missing-constraints",
            "vague-prompt",
            "ambiguous-pronoun-reference",
        ):
            self.assertIn(expected, rep.issues)
        self.assertEqual(rep.score, 0)
        self.assertEqual(len(rep.suggestions), len(rep.issues))

    def test_single_issue_needs_clarification(self) -> None:
        spec = TaskSpec(
            title="Add glob matching",
            prompt="Implement glob matching in src/rules.py and verify unit tests pass.",
            target_paths=("src/rules.py",),
            acceptance_checks=("python3 -m unittest",),
        )
        rep = audit_task_spec(spec)
        self.assertFalse(rep.passed)
        self.assertEqual(rep.spec_quality, "needs-clarification")
        self.assertEqual(rep.issues, ("missing-constraints",))
        self.assertEqual(rep.score, 75)


if __name__ == "__main__":
    unittest.main()
