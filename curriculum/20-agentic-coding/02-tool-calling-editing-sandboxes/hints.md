# Hints for 20-02: Tool Calling, Structured Editing & Safe Execution Sandboxes

## Level 1 — Validate Before Mutating, Resolve Real Paths, Classify Every Segment

Every tool execution boundary needs four independent safety layers:
1. **Schema validation** rejects missing fields, extra fields, and wrong types (especially Python's `isinstance(True, int)` pitfall) before any filesystem or shell logic runs.
2. **Path confinement** resolves symlinks with `Path.resolve()` and checks `relative_to(root)` so neither `../` traversal nor an in-repo symlink pointing to `/etc/passwd` can escape `workspace_root`.
3. **Two-phase atomic patching** locates *every* `EditHunk` against the original file text and checks for overlaps before writing a temporary file and atomically swapping with `os.replace`.
4. **Command classification** splits compound commands (`&&`, `||`, `;`, `|`) and returns the highest risk (`DENY > REQUIRE_APPROVAL > ALLOW`).

## Level 2 — Exact Mechanics for Validation, Confinement & Atomic Edits

### Strict Type Checking
In Python, `bool` is a subclass of `int`, so `isinstance(True, int)` is `True`! Check `isinstance(val, int) and not isinstance(val, bool)` for `FieldType.INTEGER`, and `isinstance(val, bool)` for `FieldType.BOOLEAN`. Never coerce `"42"` to `42`.

### Two-Phase Multi-Edit Algorithm
1. Read `original` once.
2. For each `EditHunk`, collect all non-overlapping occurrences `[start, end)` via `original.find(hunk.target, pos)`.
3. If `len(spans) == 0` raise `EditError`; if `len(spans) > 1` and not `(hunk.replace_all or allow_multiple_matches)` raise `EditError`.
4. Combine all spans across all hunks, sort by `(start, end)`, and verify `prev_end <= curr_start` for every adjacent pair (otherwise raise `EditError` before touching disk).
5. Rebuild the string in one pass, write to `NamedTemporaryFile(dir=target.parent, delete=False)`, flush, and `os.replace(tmp_name, target)`.

## Level 3 — Subtle Security & Transcript Pitfalls

```python
# Symlink-safe confinement using Path.resolve() + relative_to():
root = Path(workspace_root).resolve(strict=False)
candidate = Path(requested_path) if Path(requested_path).is_absolute() else root / requested_path
resolved = candidate.resolve(strict=False)
try:
    rel = resolved.relative_to(root).as_posix()
except ValueError as exc:
    raise SandboxViolationError(f"path escapes workspace: {requested_path}") from exc
```

Watch out for four subtle traps:
1. Check `is_sensitive_path(rel)` against both the full POSIX relative path (e.g., `.git/config`, `.aws/credentials`) and the basename (e.g., `.env`, `.env.local`, `id_rsa`, `*.pem`, `*.key`)—with case-insensitive matching.
2. In `apply_structured_edits`, make sure `edits` is non-empty and `target_file.is_file()`; if any hunk fails, the original file bytes on disk must remain 100% untouched.
3. In `classify_shell_command`, check pipe-to-shell across the *full* command (`curl ... | sh`, `wget ... | bash`) as well as per-segment destructive/exfiltration rules before downgrading to `ALLOW`.
4. In `ToolHarness.execute_call`, **every** invocation—including validation errors, sandbox violations, edit errors, denied commands, and approval-required blocks—must append an immutable `TranscriptEntry` with a strictly increasing `seq` (`1, 2, 3, ...`).
