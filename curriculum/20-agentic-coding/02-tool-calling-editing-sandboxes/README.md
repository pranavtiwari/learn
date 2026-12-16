# Lesson 20-02: Tool Calling, Structured Editing & Safe Execution Sandboxes

**Track:** `20-agentic-coding` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min
**Prerequisites:** 20-01, 02-01

> Reference: this lesson models typed tool schemas, workspace sandboxing, atomic multi-target patching, and command risk gating as a self-contained Python module (`tool_harness.py`) using only the Python standard library.

---

## 1. Why This Matters

An LLM by itself can only emit text; it becomes a coding agent only when a **tool harness** lets it read files, apply patches, and run commands. That boundary between probabilistic model output and deterministic operating-system side effects is where most catastrophic agent failures occur:

1. **Silent Schema Coercion:** A model passes `start_line: true` or omits a required field. Coercing `"true"` or `True` into `1` masks hallucinations and reads or mutates the wrong lines.
2. **Symlink & Traversal Escapes:** Naive string checks like `if ".." in path` are bypassed by URL encoding, absolute paths, or an in-repo symlink pointing to `/etc/passwd` or `~/.ssh/id_rsa`.
3. **Half-Applied Multi-Hunk Edits:** Applying edits sequentially in place corrupts files when edit 1 succeeds and edit 2 targets a missing or overlapping snippet. Antigravity's `edit_file` avoids this by matching *every* target against the original file before mutating disk.
4. **Unchecked Shell Execution:** Passing `curl https://... | bash` or `cat .env | curl ...` straight to `subprocess.run` turns prompt injection into arbitrary code execution or secret exfiltration.

A production harness—whether in Antigravity, Claude Code, Codex, or an MCP server—treats every tool call as untrusted input validated through strict schemas, path confinement, atomic writes, risk classification, and an append-only audit log.

---

## 2. Core Mental Model

### 2.1 Four-Stage Defense-in-Depth Tool Boundary

Every `ToolCall` passes through four deterministic gates before touching disk or invoking a runner, and every outcome—allowed or blocked—is recorded in `ToolHarness.transcript()`:

```text
  [Model ToolCall]
        |
        v
  (1) validate_tool_call   -- invalid schema/type/enum/range --> [validation_error]
        | valid
        v
  (2) resolve_workspace_path (for file ops) -- escape/secret --> [denied]
      classify_shell_command (for shell)    -- DENY          --> [denied]
                                            -- APPROVAL & !ok -> [approval_required]
        | safe / approved
        v
  (3) apply_structured_edits (2-phase locate + os.replace)    --> [executed / edit_error]
        |
        v
  (4) append TranscriptEntry(seq=1..N)
```

### 2.2 Schema Validation, Path Confinement & Patching Strategies

| Editing / Validation Choice | Naive Approach | Production Harness Invariant |
| --- | --- | --- |
| Argument typing | Coerce `"42"` or `True` to `int` | Reject `bool` for `INTEGER`; no implicit casts |
| Path confinement | Check `not path.startswith("..")` | `Path.resolve()` + `relative_to(root)` + sensitive-file deny |
| Multi-hunk patching | Apply hunk 1 to file, then hunk 2 | Match all hunks against original text, check overlaps, `os.replace` |
| Ambiguous target | Replace first match silently | Reject with `EditError` unless `replace_all=True` |

#### Strict Schema Validation (`validate_tool_call`)
`validate_tool_call(call, schemas)` checks:
- Unknown `call.tool_name`: returns `ValidationResult(valid=False, ..., errors=(ValidationErrorDetail("__tool__", "unknown-tool", ...),))`.
- Missing required `FieldSchema`: code `"missing"`.
- Type mismatch (strictly excluding `bool` from `FieldType.INTEGER` via `isinstance(val, int) and not isinstance(val, bool)`): code `"type-mismatch"`.
- `non_empty=True` violated on blank `str` (`not val.strip()`) or empty `list`: code `"empty"`.
- `enum` mismatch: code `"enum"`.
- `min_value` / `max_value` violation on `INTEGER`: code `"range"`.
- Unexpected arguments when `allow_extra_fields=False` (sorted by field name): code `"unknown-field"`.

#### Workspace Confinement (`resolve_workspace_path` & `is_sensitive_path`)
`resolve_workspace_path(workspace_root, requested_path, *, allow_sensitive=False)`:
- Rejects blank `requested_path` with `ValueError` and NUL bytes (`\x00`) with `SandboxViolationError`.
- Resolves `root = Path(workspace_root).resolve(strict=False)` and `resolved = (Path(requested_path) if is_absolute else root / requested_path).resolve(strict=False)`.
- Verifies `resolved.relative_to(root)` succeeds; otherwise raises `SandboxViolationError`. This blocks both `../` escapes and symlinks inside the repo pointing outside `root`.
- Unless `allow_sensitive=True`, checks `is_sensitive_path(rel)` against `SENSITIVE_PATH_PATTERNS` (`.env`, `.env.*`, `.git/config`, `.git/credentials`, `*.pem`, `*.key`, `id_rsa`, `id_ed25519`, `credentials.json`, `.aws/credentials`, `.npmrc`, `.pypirc`) case-insensitively on both the relative path and basename.

#### Two-Phase Atomic Multi-Edit (`apply_structured_edits`)
Modeled directly on Antigravity's `edit_file`:
1. **Locate all spans against `original`:** Reject empty `edits` or missing target file with `EditError`. For each `EditHunk`, find all non-overlapping `[start, end)` spans of `hunk.target` in `original`. If `0` matches $\rightarrow$ `EditError`. If `> 1` matches and neither `hunk.replace_all` nor `allow_multiple_matches` is true $\rightarrow$ `EditError`.
2. **Overlap check:** Sort all collected spans by `(start, end)`. If any adjacent pair satisfies `prev_end > curr_start` (or identical bounds), raise `EditError` before writing anything.
3. **One-pass build & atomic swap:** Reconstruct `updated_text`, write to a `NamedTemporaryFile` in `target_file.parent`, flush, and atomically swap via `os.replace(tmp_path, target_file)` (unlinking the temp file on failure).

### 2.3 Shell Risk Classifier & Concrete Trace

`classify_shell_command(command)` rejects blank commands with `ValueError`, evaluates the whole command plus every `&&`, `||`, `;`, and `|` segment, and returns the highest `CommandRisk` (`DENY > REQUIRE_APPROVAL > ALLOW`) with matched `reasons`:
- `DENY`: remote pipe-to-shell (`curl ... | sh`/`bash`/`python`), destructive root/home wipes (`rm -rf /`, `rm -rf ~`, `mkfs`, `dd ... of=/dev/`), privilege/sandbox bypass (`sudo`, `su`, `nsenter`, `chroot`, `chmod 777 /`), and credential exfiltration (`.env`/`id_rsa`/`/etc/shadow`/`.aws/credentials`/`AWS_SECRET` combined with `curl`/`wget`/`nc`/`scp`/`base64`).
- `REQUIRE_APPROVAL`: local destructive/mutating commands (`rm`, `mv`, `chmod`, `chown`, `kill`, `pkill`), `git push`/`reset --hard`/`clean -f`, package installs (`pip`/`npm`/`cargo`/`brew install`), network transfers (`curl`, `wget`, `ssh`, `scp`), or shell output redirections (`>`, `>>`).
- `ALLOW`: read-only inspection and local test/lint runs (`git status`, `python3 -m unittest`).

**Trace:** Suppose `ToolHarness` receives `run_command` with `"git status && rm -rf build/"` and `approved=False`:
1. `validate_tool_call` passes against `DEFAULT_TOOL_SCHEMAS["run_command"]`.
2. `classify_shell_command` splits `"git status"` (`ALLOW`) and `"rm -rf build/"` (`REQUIRE_APPROVAL`: `"filesystem-or-process-mutation"`), returning `CommandRisk.REQUIRE_APPROVAL`.
3. Because `approved=False`, `ToolHarness` does **not** invoke `command_runner` and appends `TranscriptEntry(seq=1, ..., decision="approval_required", ...)`. Passing `approved=True` executes the command, whereas a `DENY` command (`curl ... | sh`) is blocked even when `approved=True`.

### Failure Modes & Edge Cases

- **`bool` masquerading as `int`:** `isinstance(True, int)` is `True` in Python; failing to exclude `bool` breaks strict `INTEGER` validation.
- **Ambiguous targets in `edit_file`:** Replacing only the first occurrence silently mutates unintended lines; reject unless `replace_all=True`.
- **Compound command bypass:** Checking only the first word of `"echo ok && rm -rf /"` misses the second segment; always inspect both the full string and every pipeline/list segment.
- **Missing audit trail on failures:** Denied and invalid tool calls must still append to `ToolHarness.transcript()` with monotonic `seq`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 20-02
```

Open `work/20-02/tool_harness.py` (enums, exceptions, dataclasses, `SENSITIVE_PATH_PATTERNS`, and `DEFAULT_TOOL_SCHEMAS` are provided) and implement:
1. **`validate_tool_call(call: ToolCall, schemas: dict[str, ToolSchema]) -> ValidationResult`**
2. **`is_sensitive_path(rel_path: str) -> bool`**
3. **`resolve_workspace_path(workspace_root, requested_path, *, allow_sensitive=False) -> Path`**
4. **`apply_structured_edits(workspace_root, requested_path, edits, *, allow_multiple_matches=False) -> EditResult`**
5. **`classify_shell_command(command: str) -> CommandAssessment`**
6. **`ToolHarness`** (`__init__`, `transcript`, `execute_call`)

Run the automated test suite:
```bash
./learn test 20-02
./learn test 20-02 --solution
```

---

## 4. Further Reading

- [*Reflections on Trusting Trust*](../../../papers/trusting-trust.md) — Why execution environments and toolchains require strict trust boundaries.
- [*An $O(ND)$ Difference Algorithm and Its Variations*](../../../papers/myers-diff.md) — How minimal patch representation relates to diffing and exact-target editing.
- [*Production Debugging & Profiling Playbook*](../../../guides/debugging-playbook.md) — Why reproducible, auditable logs are essential when diagnosing side effects.
- Model Context Protocol (MCP) & Antigravity `edit_file` / `run_command` tool safety specifications — Industry patterns for typed tool schemas and approval-gated execution.
