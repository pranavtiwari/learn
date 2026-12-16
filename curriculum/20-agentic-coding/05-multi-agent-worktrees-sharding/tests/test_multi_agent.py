from __future__ import annotations

import unittest

from multi_agent import (
    CycleError,
    LineHunk,
    MergeConflictError,
    OwnershipConflictError,
    ReviewerGate,
    ReviewerGateError,
    ReviewReport,
    ReviewVerdict,
    TaskNode,
    WorkerPatch,
    WorkspaceMode,
    allocate_token_budgets,
    build_worker_brief,
    merge_worker_patches,
    normalize_repo_path,
    paths_overlap,
    schedule_waves,
)


class TestTaskSchedulerAndWorktrees(unittest.TestCase):
    def test_topological_waves_and_disjoint_inherit_allowed(self) -> None:
        t1 = TaskNode("api", "API Worker", "Build endpoints", owned_paths=("src/api",))
        t2 = TaskNode("ui", "UI Worker", "Build views", owned_paths=("src/ui",))
        t3 = TaskNode(
            "verify",
            "Verifier",
            "Run integration suite",
            depends_on=("api", "ui"),
            owned_paths=(),
        )
        waves = schedule_waves([t3, t2, t1])
        self.assertEqual(len(waves), 2)
        self.assertEqual([t.task_id for t in waves[0]], ["api", "ui"])
        self.assertEqual([t.task_id for t in waves[1]], ["verify"])

    def test_overlapping_inherit_rejected_but_worktrees_allowed(self) -> None:
        a = TaskNode("a", "Worker A", "Edit auth", owned_paths=("src/auth",), workspace=WorkspaceMode.INHERIT)
        b = TaskNode("b", "Worker B", "Edit login", owned_paths=("src/auth/login.py",), workspace=WorkspaceMode.INHERIT)
        with self.assertRaises(OwnershipConflictError):
            schedule_waves([a, b])

        # Isolating both overlapping writers in branch/share worktrees permits parallelism.
        a_iso = TaskNode("a", "Worker A", "Edit auth", owned_paths=("src/auth",), workspace=WorkspaceMode.BRANCH)
        b_iso = TaskNode("b", "Worker B", "Edit login", owned_paths=("src/auth/login.py",), workspace=WorkspaceMode.SHARE)
        waves = schedule_waves([a_iso, b_iso])
        self.assertEqual(len(waves), 1)
        self.assertEqual([t.task_id for t in waves[0]], ["a", "b"])

    def test_cycle_and_path_validation(self) -> None:
        c1 = TaskNode("c1", "W1", "step 1", depends_on=("c2",))
        c2 = TaskNode("c2", "W2", "step 2", depends_on=("c1",))
        with self.assertRaises(CycleError):
            schedule_waves([c1, c2])

        self.assertTrue(paths_overlap("./src/app/", "src/app/main.py"))
        self.assertFalse(paths_overlap("src/app", "src/app2"))
        with self.assertRaises(ValueError):
            normalize_repo_path("../etc/passwd")
        with self.assertRaises(ValueError):
            normalize_repo_path("/abs/path.py")


class TestWorkerBriefAndBudgets(unittest.TestCase):
    def test_budget_allocation_and_fresh_brief_isolation(self) -> None:
        t1 = TaskNode(
            "shard-1",
            "Shard 1",
            "Implement parser",
            deliverables=("parser.py",),
            verify_commands=("python3 -m unittest",),
            estimated_tokens=3000,
        )
        t2 = TaskNode(
            "shard-2",
            "Shard 2",
            "Implement planner",
            deliverables=("planner.py",),
            verify_commands=("python3 -m unittest",),
            estimated_tokens=9000,
        )
        alloc = allocate_token_budgets([t1, t2], total_budget=6000, min_per_task=1000)
        self.assertEqual(sum(alloc.per_task_budgets.values()), 6000)
        self.assertGreater(alloc.per_task_budgets["shard-2"], alloc.per_task_budgets["shard-1"])

        brief = build_worker_brief(
            t1,
            token_budget=180,
            context_snippets=(("spec: use RFC8259", 30), ("huge trace log", 500)),
            coordinator_history=("SECRET_COORDINATOR_CHAT_BLOAT",),
        )
        self.assertIn("Implement parser", brief.prompt)
        self.assertIn("python3 -m unittest", brief.prompt)
        self.assertNotIn("SECRET_COORDINATOR_CHAT_BLOAT", brief.prompt)
        self.assertEqual(brief.trimmed_context_items, ("spec: use RFC8259",))
        self.assertLessEqual(brief.used_tokens, 180)

        missing_verify = TaskNode("bad", "W", "goal", deliverables=("a.py",))
        with self.assertRaises(ValueError):
            build_worker_brief(missing_verify, token_budget=2000)


class TestMergeAndReviewerGate(unittest.TestCase):
    def test_non_overlapping_line_merge_and_conflict_rejection(self) -> None:
        base = {
            "app.py": (
                "line1",
                "line2",
                "line3",
                "line4",
                "line5",
                "line6",
            )
        }
        p1 = WorkerPatch(
            "t1",
            "w1",
            (LineHunk("app.py", 1, 2, ("L1_new", "L1_extra", "L2_new")),),
        )
        p2 = WorkerPatch(
            "t2",
            "w2",
            (LineHunk("app.py", 5, 6, ("L5_new",)),),
        )
        merged = merge_worker_patches(base, [p1, p2])
        self.assertEqual(
            merged["app.py"],
            ("L1_new", "L1_extra", "L2_new", "line3", "line4", "L5_new"),
        )
        # Base dict must remain immutable.
        self.assertEqual(len(base["app.py"]), 6)

        # Overlapping hunks must raise MergeConflictError rather than overwriting.
        p_overlap = WorkerPatch("t3", "w3", (LineHunk("app.py", 2, 4, ("conflict",)),))
        with self.assertRaises(MergeConflictError) as ctx:
            merge_worker_patches(base, [p1, p_overlap])
        self.assertEqual(len(ctx.exception.conflicts), 1)

    def test_reviewer_gate_enforces_independent_approval(self) -> None:
        gate = ReviewerGate()
        p1 = WorkerPatch("t1", "worker-a", (LineHunk("a.py", 1, 1, ("x",)),))
        p2 = WorkerPatch("t2", "worker-b", (LineHunk("b.py", 1, 1, ("y",)),))

        # Self-approval must fail.
        with self.assertRaises(ReviewerGateError):
            gate.verify_landing(
                [p1],
                [ReviewReport("worker-a", "t1", ReviewVerdict.APPROVED)],
            )

        # Changes requested must fail.
        with self.assertRaises(ReviewerGateError):
            gate.verify_landing(
                [p1],
                [ReviewReport("reviewer-1", "t1", ReviewVerdict.CHANGES_REQUESTED, ("fix bug",))],
            )

        # Independent approvals pass.
        approved = gate.verify_landing(
            [p1, p2],
            [
                ReviewReport("reviewer-1", "t1", ReviewVerdict.APPROVED),
                ReviewReport("worker-a", "t2", ReviewVerdict.APPROVED),
            ],
        )
        self.assertEqual(approved, ("t1", "t2"))


if __name__ == "__main__":
    unittest.main()
