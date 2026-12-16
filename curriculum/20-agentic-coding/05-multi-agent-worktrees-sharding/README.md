# Lesson 20-05: Multi-Agent Delegation, Git Worktrees & Parallel Task Sharding

**Track:** `20-agentic-coding` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min
**Prerequisites:** 20-03, 02-02

> Reference: self-contained multi-agent scheduler, brief builder, line-range
> worktree merger, and review gate module using Python 3.9+ stdlib only.

---

## 1. Why This Matters

Spawning multiple coding agents without isolation or ownership rules produces
corrupted files, wasted context, and silent regressions. When two agents edit
the same working tree simultaneously, one overwrites the other's imports or
leaves half-written tests. When a coordinator dumps its entire 40-turn
conversation into every worker's prompt, subagents inherit irrelevant dead ends
and hit context limits immediately. And when a worker marks its own patch
"done" without an independent reviewer, broken edge cases land directly on
`main`.

Production orchestrators — such as **Antigravity** (`invoke_subagent` with
`workspace="inherit"` vs. `"branch"`/`"share"`, fresh context briefs, and
independent verifier subagents), Claude Code worktree agents, and parallel CI
sharding runners — rely on four strict mechanisms:

1. **Wave scheduling with write-ownership checks:** Group tasks into
   dependency waves; allow shared-workspace (`inherit`) parallelism only for
   disjoint paths, and require isolated git worktrees (`branch`/`share`) for
   overlapping writers.
2. **Fresh, self-contained worker briefs:** Allocate bounded token budgets and
   send each worker only its role, goal, owned paths, deliverables, and verify
   commands — never raw coordinator history.
3. **Conflict-aware branch merging:** Validate that integrated hunks over base
   line ranges are disjoint (`MergeConflictError` on overlap) instead of
   silently overwriting lines.
4. **Independent reviewer sign-off:** Block landing unless every worker patch
   receives an `APPROVED` report from a distinct reviewer (`reviewer_id != worker_id`).

---

## 2. Core Mental Model

### 2.1 Sharded Wave Execution & Worktree Integration

```text
  TaskNode DAG --(schedule_waves)--> Wave 0: [api (branch), ui (branch)]
                                        |
              build_worker_brief() <----+  (fresh prompt, drops parent bloat)
                                        |
                                        v
                                  WorkerPatch hunks (1-based line ranges)
                                        |
                                        v
                              merge_worker_patches() --overlap--> MergeConflictError
                                        | (disjoint hunks applied bottom-up)
                                        v
                                ReviewerGate.verify_landing() --self/fail--> ReviewerGateError
                                        | (independent APPROVED)
                                        v
                                     Wave 1: [verify (inherit, read-only)]
```

### 2.2 Workspace Modes Compared

| Mode | Backing Copy | Parallel Overlapping Writers? | Typical Use Case |
|---|---|---|---|
| `inherit` | Shared parent working tree | No (`OwnershipConflictError`) | Disjoint modules or read-only verifiers |
| `branch` | Isolated git clone/worktree | Yes (resolved at merge time) | Independent feature shards with potential file overlap |
| `share` | Isolated working copy sharing repo storage | Yes (resolved at merge time) | High-volume parallel authors editing shared codebase |

### 2.3 Worked Example: Wave Scheduling, Budget Split & Bottom-Up Merge

Consider three tasks: `api` (`owned_paths=("src/api",)`, `estimated_tokens=3000`),
`ui` (`owned_paths=("src/api/ui.py",)`, `estimated_tokens=9000`), and `verify`
(`depends_on=("api", "ui")`, `owned_paths=()`). If `api` and `ui` both use
`WorkspaceMode.INHERIT`, `schedule_waves` places both in Wave 0, detects that
`"src/api"` is a directory prefix of `"src/api/ui.py"`, and raises
`OwnershipConflictError`. Switching both to `WorkspaceMode.BRANCH` clears Wave 0,
and `verify` runs alone in Wave 1.

Given `total_budget=6000` and `min_per_task=1000` across `api` and `ui`, each
starts with `1000`, leaving a pool of `4000` split proportionally by
`estimated_tokens` (`3000:9000` = `1:3`), yielding `2000` for `api` and `4000`
for `ui`. Finally, if `api` replaces lines `[1, 2]` (expanding 2 lines into 3)
and `ui` replaces lines `[5, 6]` of a 6-line `app.py`, `merge_worker_patches`
checks `max(1, 5) <= min(2, 6)` (`5 <= 2` is `False`, no overlap) and applies
`[5, 6]` *before* `[1, 2]` so line shift from the earlier hunk never corrupts
lines `5..6`.

### 2.4 Complexity & Design Trade-offs

- **Kahn's wave scheduling:** Runs in $O(V + E + \sum_w |W_w|^2 \cdot P)$
  where $P$ is path comparisons per wave — negligible for typical subagent DAGs
  while guaranteeing deterministic wave order.
- **Line-range merge vs. semantic AST merge:** Interval checks on base lines
  are $O(H^2)$ per file and deterministic, deliberately failing fast to force
  explicit conflict resolution rather than guessing intent on adjacent edits.

### 2.5 Failure Modes & Edge Cases

- **Path prefix traps & traversal:** `"src/app"` and `"src/app2"` do **not**
  overlap (`paths_overlap` checks `b.startswith(a + "/")`, not raw string prefix).
  Absolute paths (`/etc/...`) and `..` traversal must raise `ValueError`.
- **Cycles & unknown dependencies:** Self-dependencies or multi-node cycles in
  `depends_on` raise `CycleError`; missing dependency IDs or duplicate `task_id`s
  raise `ValueError`.
- **Incomplete briefs & leaky history:** Tasks missing `deliverables` or
  `verify_commands`, or `token_budget` smaller than header tokens, raise
  `ValueError`. `coordinator_history` must never appear in `WorkerBrief.prompt`.
- **Self-approval & dirty approvals:** `ReviewerGate.verify_landing` raises
  `ValueError` if an `APPROVED` `ReviewReport` has non-empty `findings`, and
  raises `ReviewerGateError` if any `WorkerPatch` lacks an `APPROVED` report
  from a `reviewer_id != patch.worker_id`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 20-05
```

Open `work/20-05/multi_agent.py`. Enums (`WorkspaceMode`, `ReviewVerdict`),
exceptions (`CycleError`, `OwnershipConflictError`, `MergeConflictError`,
`ReviewerGateError`), helpers (`estimate_tokens`, `normalize_repo_path`), and
frozen dataclasses (`TaskNode`, `WorkerBrief`, `BudgetAllocation`, `LineHunk`,
`WorkerPatch`, `ReviewReport`) are provided. Implement:

1. **`paths_overlap(path_a, path_b) -> bool`** — directory-aware relative POSIX path overlap check.
2. **`schedule_waves(tasks) -> tuple[tuple[TaskNode, ...], ...]`** — topological wave grouping (sorted by `task_id`), `CycleError` detection, and wave-level `OwnershipConflictError` validation.
3. **`allocate_token_budgets(tasks, total_budget, *, min_per_task=1000) -> BudgetAllocation`** — `min_per_task` baseline plus largest-remainder proportional split of remaining pool.
4. **`build_worker_brief(task, *, token_budget, context_snippets=(), coordinator_history=()) -> WorkerBrief`** — fresh self-contained brief dropping `coordinator_history`, requiring `deliverables` and `verify_commands`, and greedily fitting `context_snippets`.
5. **`merge_worker_patches(base_files, patches) -> dict[str, tuple[str, ...]]`** — pairwise interval conflict detection (`MergeConflictError` with `.conflicts`) and reverse line-order application.
6. **`ReviewerGate.verify_landing(patches, reviews) -> tuple[str, ...]`** — enforce independent `APPROVED` sign-off with empty findings for every patch.

Run the automated test suite:

```bash
./learn test 20-05
./learn test 20-05 --solution
```

---

## 4. Further Reading

- [An $O(ND)$ Difference Algorithm (Myers Diff)](../../../papers/myers-diff.md) —
  how line-based diffs and three-way merges detect hunks and conflicts.
- [MapReduce: Simplified Data Processing on Large Clusters](../../../papers/mapreduce.md) —
  sharding independent work across workers with deterministic barriers.
- [End-to-End Arguments in System Design](../../../papers/end-to-end-arguments.md) —
  why verification gates must live at the landing boundary, not just inside workers.
- [Observability Stack Guide](../../../guides/observability-stack.md) — tracking
  per-shard budgets, waves, and verification telemetry.
