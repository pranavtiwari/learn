# Lesson 20-03: Plan-Execute Workflows, Spec-Driven Loops & Automated Verification Gates

**Track:** `20-agentic-coding` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min
**Prerequisites:** 20-01, 00-02

> Reference: this lesson models phase-gated planning, verification-gated execution, scope-drift detection, and thrashing handback as a self-contained Python module (`plan_loop.py`) using only the Python standard library.

---

## 1. Why This Matters

When an AI coding agent tackles a multi-file change in one unstructured loop, three failure modes dominate production traces:

1. **Premature Editing:** Before understanding how callers and tests interact, the agent edits the first file it reads, breaks three invariants elsewhere, and spends ten turns chasing symptoms.
2. **Scope Drift & Unverified Claims:** The agent touches files outside the agreed task, skips re-running tests after its final edit, or claims `"all tests pass"` after running a linter or an unrelated script.
3. **Thrashing Loops:** Faced with a stubborn `AssertionError`, an unguided executor repeats nearly identical edits five times in a row, burning tokens and corrupting working state instead of stepping back to rethink the design.

Systems like **Antigravity** (which separates a read-only planning/verification model from an execution model and exposes `enter_plan_mode` for explicit handback), Claude Code's plan mode, and spec-driven coding pipelines solve this with a **phase-gated state machine**: forbid writes during planning, require an explicit `PlanSpec`, gate completion behind deterministic verification commands, and force a structured handback whenever fix attempts thrash.

---

## 2. Core Mental Model

### 2.1 The Phase-Gated Plan/Execute State Machine

`PlanExecutor` enforces four explicit phases (`WorkflowPhase`): `PLAN`, `EXECUTE`, `HANDBACK`, and `DONE`:

```text
   (read_file / search only)
  +------+  submit_plan(PlanSpec)   +---------+  finish(claimed_files)   +------+
  | PLAN | -----------------------> | EXECUTE | -----------------------> | DONE |
  +------+                          +----+----+  (all cmds pass, 0 drift)+------+
                                      |    ^
         repeat failure / max fixes / |    | submit_plan(revised_plan)
         enter_plan_mode(reason)      v    |
                                   +----------+
                                   | HANDBACK |
                                   +----------+
```

### 2.2 Comparing Unstructured vs. Verification-Gated Loops

| Mechanism | Single-Loop Agent | Verification-Gated `PlanExecutor` |
| --- | --- | --- |
| Exploration writes | Edits immediately during discovery | `PLAN` blocks `EDIT_FILE` / `EXEC_WRITE` (`PhaseViolationError`) |
| Plan contract | Implicit mental notes | `PlanSpec` requires `goal`, `steps`, `target_files`, `verification_commands`, `replan_if` |
| Out-of-scope edits | Silently edits unrelated modules | Rejects edits outside `target_files` (`ScopeDriftError`) |
| Final edit check | Can claim done after stale test run | Any edit clears `verified_commands_since_edit`; all commands must re-pass |
| Repeated failure | Infinite edit-fail-edit thrashing | Transitions to `HANDBACK` with `HandbackReport` |

### 2.3 Phase Rules, Verification Gates & Thrashing Detection

#### `PLAN` vs. `EXECUTE` Isolation
- `PlanExecutor` starts in `WorkflowPhase.PLAN` with `max_fix_attempts >= 1` (default `3`), `repeat_failure_threshold >= 2` (default `2`), and `allow_scope_expansion=False`.
- `perform_exploration(action, path="")` is permitted in `PLAN` or `EXECUTE` **only** for `ActionType.READ_FILE` and `ActionType.SEARCH`. Passing `EDIT_FILE`, `EXEC_WRITE`, `RUN_VERIFY`, or calling it in `HANDBACK`/`DONE` raises `PhaseViolationError`.
- `submit_plan(plan)` is allowed only in `PLAN` or `HANDBACK`. `PlanSpec` rejects empty `goal`, `steps`, `target_files`, `verification_commands`, or `replan_if` with `ValueError`. Submitting a plan transitions to `EXECUTE`, resets `fix_attempts`, `failure_counts`, `completed_steps`, `verified_commands_since_edit`, and `handback_report`, while **preserving** `modified_files` and `unverified_files` across replans so previously touched files cannot bypass verification.

#### Scope Drift & Edit-Invalidation Gates
- `record_edit(file_path, *, step_id=None)` requires `EXECUTE`. It normalizes `file_path` (`\` $\rightarrow$ `/`, strip leading `./`). If `allow_scope_expansion` is `False` and `file_path` is not in `plan.target_files`, it raises `ScopeDriftError` without mutating state.
- If `step_id` is supplied and missing from `plan.steps`, raise `ValueError`; otherwise record `step_id` in `completed_steps` (ordered unique).
- Recording an edit adds the normalized path to `modified_files` and `unverified_files`, clears `verified_commands_since_edit`, and sets `_dirty_since_verify = True`—because any new edit invalidates prior test passes. `record_exec_write(command)` likewise requires `EXECUTE`, validates non-empty `command`, clears `verified_commands_since_edit`, and marks state dirty.

#### Verification & Thrashing Handback
- `record_verification(result)` requires `EXECUTE` and appends `result` to `verification_history`.
- When `result.passed` is `True`: if `result.command` is in `plan.verification_commands`, record it in `verified_commands_since_edit`. Once `set(plan.verification_commands).issubset(verified_commands_since_edit)`, clear `unverified_files` and `_dirty_since_verify`.
- When `result.passed` is `False`: increment `fix_attempts`, compute `sig = result.failure_signature.strip() or f"exit:{result.exit_code}:{result.command}"`, and increment `failure_counts[sig]`.
  - If `failure_counts[sig] >= repeat_failure_threshold`: transition to `HANDBACK` with `HandbackReport(reason="repeated-failure-signature", ...)`.
  - Else if `fix_attempts >= max_fix_attempts`: transition to `HANDBACK` with `HandbackReport(reason="max-fix-attempts", ...)`.
- `enter_plan_mode(reason)` requires `EXECUTE` and non-empty `reason`, transitioning to `HANDBACK` with `HandbackReport(reason="manual-replan", summary=reason, ...)`.
- `finish(claimed_files=())` requires `EXECUTE`. If any normalized path in `claimed_files` is absent from `modified_files`, raise `ScopeDriftError`. If `unverified_files` is non-empty, `_dirty_since_verify` is `True`, or not all `plan.verification_commands` have passed since the latest edit, raise `VerificationGateError`. Otherwise transition to `DONE`.

### 2.4 Concrete Trace

Suppose `max_fix_attempts = 5`, `repeat_failure_threshold = 2`, and `plan.verification_commands = ("python3 -m unittest",)`:
1. In `PLAN`, `record_edit("src/auth.py")` raises `PhaseViolationError`. `submit_plan(plan)` moves to `EXECUTE`.
2. `record_edit("./src/auth.py", step_id="s1")` records `"src/auth.py"` in `modified_files` and `unverified_files`.
3. Two failing runs with `failure_signature="AssertionError: expected 401 got 200"` increment `fix_attempts` to `2` and `failure_counts[sig]` to `2 == repeat_failure_threshold` $\rightarrow$ transitions to `HANDBACK` with `reason="repeated-failure-signature"`.
4. `submit_plan(revised_plan)` transitions back to `EXECUTE`, resets `fix_attempts=0`, and retains `unverified_files=("src/auth.py",)`.
5. Passing `"python3 -m unittest"` clears `unverified_files`, allowing `finish(claimed_files=["src/auth.py"])` to reach `DONE`.

### Failure Modes & Edge Cases

- **Unrelated passing command:** Passing `"echo ok"` when `plan.verification_commands` expects `"python3 -m unittest"` must not clear `unverified_files`.
- **Multi-command plans:** Passing only tests when a linter is also listed in `verification_commands` must still block `finish()` with `VerificationGateError`.
- **Zero-edit plans:** Calling `finish()` right after `submit_plan()` without running `verification_commands` must raise `VerificationGateError`.
- **Invalid constructor bounds:** `max_fix_attempts < 1` or `repeat_failure_threshold < 2` raises `ValueError`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 20-03
```

Open `work/20-03/plan_loop.py` (enums, exceptions, `PlanStep`, `PlanSpec`, `VerificationResult`, `HandbackReport`, and `ExecutionSnapshot` are provided) and implement `PlanExecutor`:
1. **`__init__(self, *, max_fix_attempts=3, repeat_failure_threshold=2, allow_scope_expansion=False)`**
2. **`snapshot(self) -> ExecutionSnapshot`**
3. **`perform_exploration(self, action: ActionType, path: str = "") -> None`**
4. **`submit_plan(self, plan: PlanSpec) -> ExecutionSnapshot`**
5. **`record_edit(self, file_path: str, *, step_id: str | None = None) -> ExecutionSnapshot`**
6. **`record_exec_write(self, command: str) -> ExecutionSnapshot`**
7. **`record_verification(self, result: VerificationResult) -> ExecutionSnapshot`**
8. **`enter_plan_mode(self, reason: str) -> ExecutionSnapshot`**
9. **`finish(self, claimed_files: list[str] | tuple[str, ...] = ()) -> ExecutionSnapshot`**

Run the automated test suite:
```bash
./learn test 20-03
./learn test 20-03 --solution
```

---

## 4. Further Reading

- [*Production Debugging & Profiling Playbook*](../../../guides/debugging-playbook.md) — Hypothesis-measure-narrow loops and why guessing without verification wastes iterations.
- [*Out of the Tar Pit*](../../../papers/out-of-the-tar-pit.md) — Managing state transitions explicitly to prevent hidden coupling and drift.
- [*Observability Stack*](../../../guides/observability-stack.md) — Using structured telemetry and failure signatures to detect regressions rather than masking symptoms.
- Antigravity Planner/Executor architecture (`enter_plan_mode`) & Spec-Driven Agent Loops — Separating read-only planning from bounded, test-verified execution.
