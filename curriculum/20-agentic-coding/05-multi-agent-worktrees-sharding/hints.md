# Hints for 20-05: Multi-Agent Delegation, Git Worktrees & Parallel Task Sharding

## Level 1 — Model Waves, Ownership, and Worktree Isolation Separately

Think of multi-agent execution as three clean layers:
1. **Dependency wave scheduling (`schedule_waves`)** groups tasks by topological level (`in_degree == 0` first) and checks whether any two tasks in the same wave touch overlapping paths on a shared `INHERIT` workspace.
2. **Fresh context allocation (`allocate_token_budgets`, `build_worker_brief`)** assigns explicit token budgets per task and intentionally omits `coordinator_history` so subagents start clean.
3. **Integration & verification (`merge_worker_patches`, `ReviewerGate`)** catches overlapping line edits before applying hunks bottom-up, then requires an independent reviewer (`reviewer_id != worker_id`).

## Level 2 — Path Overlap, Line-Range Intervals & Largest-Remainder Allocation

- Two normalized POSIX paths `a` and `b` overlap if `a == b`, either is `"."`, or one is a strict directory prefix (`b.startswith(a + "/")` or `a.startswith(b + "/")`). Notice `"src/app"` and `"src/app2"` do **not** overlap!
- In `schedule_waves`, overlapping writers only raise `OwnershipConflictError` when **at least one** uses `WorkspaceMode.INHERIT`; if both use `BRANCH` or `SHARE`, they execute safely in parallel worktrees.
- In `merge_worker_patches`, two inclusive 1-based hunks `[s1, e1]` and `[s2, e2]` on the same file overlap iff `max(s1, s2) <= min(e1, e2)`. Check **all** pairwise overlaps first; if none exist, apply hunks sorted by `start_line` descending so earlier line indices never shift.

## Level 3 — Subtle Edge Cases & Exact Formulas

```python
# Largest-remainder budget distribution after min_per_task baseline:
pool = total_budget - len(tasks) * min_per_task
num = pool * max(1, task.estimated_tokens)
extra = num // total_weight
# Distribute leftover tokens 1-by-1 sorted by (-(num % total_weight), task.task_id)
```

Watch out for three subtle pitfalls:
1. `normalize_repo_path` must reject leading `/` and any `..` traversal (`norm == ".."` or `norm.startswith("../")`).
2. `build_worker_brief` must require non-empty `deliverables` and `verify_commands`, raise `ValueError` if `token_budget < estimate_tokens(header)`, and pack `context_snippets` greedily in order.
3. `ReviewerGate.verify_landing` must reject an `APPROVED` report that still has non-empty `findings` (`ValueError`), and raise `ReviewerGateError` if any patch only has self-approval (`reviewer_id == worker_id`).
