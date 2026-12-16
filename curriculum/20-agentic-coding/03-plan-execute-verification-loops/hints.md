# Hints for 20-03: Plan-Execute Workflows, Spec-Driven Loops & Automated Verification Gates

## Level 1 — Separate Read-Only Planning from Verification-Gated Execution

`PlanExecutor` enforces a four-phase workflow (`PLAN -> EXECUTE -> DONE`, with `HANDBACK` for replanning):
- In `PLAN`, only read-only exploration (`READ_FILE`, `SEARCH`) is allowed; any mutation (`record_edit`, `record_exec_write`) raises `PhaseViolationError`.
- Entering `EXECUTE` requires a valid `PlanSpec` with non-empty `goal`, `steps`, `target_files`, `verification_commands`, and `replan_if` triggers.
- Every edit marks the file unverified and invalidates previously passed verification commands until *all* `plan.verification_commands` pass again.

## Level 2 — Scope Drift, Verification Gates & Thrashing Detection

### Path Normalization & Scope Drift
Normalize every path (`replace("\\", "/").strip().lstrip("./")`) when storing `plan.target_files` and comparing in `record_edit` or `finish(claimed_files)`. If `record_edit` targets a path outside `plan.target_files` (when `allow_scope_expansion=False`), raise `ScopeDriftError` without mutating `modified_files`. If `finish(claimed_files)` names a file not in `modified_files`, raise `ScopeDriftError`.

### Thrashing Detection & Handback
On each failing `VerificationResult`:
1. Increment `fix_attempts`.
2. Normalize the signature: `sig = result.failure_signature.strip() or f"exit:{result.exit_code}:{result.command}"`.
3. Increment `failure_counts[sig]`.
4. Check `failure_counts[sig] >= repeat_failure_threshold` first (`reason="repeated-failure-signature"`), then `fix_attempts >= max_fix_attempts` (`reason="max-fix-attempts"`), transitioning to `WorkflowPhase.HANDBACK` with a populated `HandbackReport`.

## Level 3 — Subtle State-Machine Pitfalls

```python
# Any new edit or exec_write invalidates prior verification passes:
self._verified_commands_since_edit.clear()
if file_path not in self._unverified_files:
    self._unverified_files.append(file_path)
```

Watch out for four subtle edge cases:
1. A passing `VerificationResult` only counts toward `verified_commands_since_edit` if `result.command` is in `plan.verification_commands`—an unrelated command cannot satisfy the verification gate.
2. Only clear `unverified_files` (and `_dirty_since_verify`) once `set(plan.verification_commands).issubset(self._verified_commands_since_edit)`.
3. When `submit_plan` resumes from `HANDBACK`, reset `fix_attempts`, `failure_counts`, `verified_commands_since_edit`, `handback_report`, and `completed_steps`, **but keep** `modified_files` and `unverified_files` so previously edited files still require verification before `finish()`.
4. `finish()` must fail with `VerificationGateError` even if `0` edits were made whenever not all `plan.verification_commands` have passed since entering `EXECUTE`.
