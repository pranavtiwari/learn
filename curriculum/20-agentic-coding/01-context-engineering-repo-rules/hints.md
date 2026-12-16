# Hints for 20-01: Agentic Coding Loop, Context Engineering & Repo Rules (AGENTS.md)

## Level 1 — Separate Rule Precedence, Token Budgeting, and Spec Auditing

Think of `context_pack.py` as three small, deterministic stages before an LLM call ever runs:
1. **Rule resolution** filters `SCOPED` rules by matching `target_paths` against each rule's `globs`, then applies `GLOBAL < WORKSPACE < SCOPED` precedence so later rules win on key collisions.
2. **Context packing** turns candidate file slices into `(score, estimated_tokens)` pairs, deduplicates overlapping slices on the same path, and greedily fills `max_tokens`.
3. **Spec auditing** inspects a `TaskSpec` for concrete scope, constraints, acceptance checks, and vague wording before burning tokens.

## Level 2 — Normalization, Scoring & Overlap Rules

### Glob & Path Normalization
Normalize every path and glob by replacing `\\` with `/` and stripping any leading `./` before matching. For `SCOPED` rules, a rule matches if any target path satisfies `fnmatchcase(path, pat)` (or basename match when `pat` has no `/`, or stripped `**/` prefix when `pat.startswith("**/")`). Sort active rules by `(scope_rank, priority, source_path, rule_id)` ascending so iterating in order naturally lets higher-precedence rules overwrite `directives[k]`.

### Packing & Non-Redundancy
Compute `score = (100.0 if s.pinned else 0.0) + (15.0 if s.modified else 0.0) + (5.0 if s.opened else 0.0) + (10.0 if norm_path in active_set else 0.0) + 3.0 * len(matched_terms)`. Sort candidates by `(-score, est_tokens, s.path, s.start_line, s.end_line)`. Two slices on the same normalized path overlap when `max(a.start_line, b.start_line) <= min(a.end_line, b.end_line)`.

## Level 3 — Concrete Pitfalls & Edge Cases

```python
# Check overlap and exact duplicate content before accepting a slice:
def _is_redundant(cand: CodeSlice, chosen: list[CodeSlice]) -> bool:
    cand_path = _normalize_path(cand.path)
    cand_body = cand.content.strip()
    for prev in chosen:
        if _normalize_path(prev.path) == cand_path:
            if max(cand.start_line, prev.start_line) <= min(cand.end_line, prev.end_line):
                return True
            if cand_body and cand_body == prev.content.strip():
                return True
    return False
```

Watch out for four edge cases:
1. `estimate_tokens("")` must return `0`, whereas any non-empty string returns `max(1, math.ceil(len(text) / 4))`.
2. If a `pinned=True` slice exceeds `max_tokens` (or cannot fit in the remaining budget), move it to `dropped` and set `pinned_overflow=True`—never silently exceed `max_tokens`.
3. `slice_file_lines` must validate `1 <= start_line <= end_line` and raise `ValueError` if `start_line` exceeds the file's line count (when non-empty) or if `text == ""`.
4. In `audit_task_spec`, check whole lowercase word tokens (`re.findall(r"[a-z0-9_]+", prompt.lower())`) so substring matches inside unrelated identifiers don't trigger false positives.
