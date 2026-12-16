# Lesson 20-01: Agentic Coding Loop, Context Engineering & Repo Rules (`AGENTS.md`)

**Track:** `20-agentic-coding` | **Difficulty:** L1 (Foundations) | **Language:** Python | **Est. Time:** 60 min
**Prerequisites:** 00-01, 00-02

> Reference: this lesson models deterministic context engineering and rule resolution as a self-contained Python module (`context_pack.py`) using only the Python standard library.

---

## 1. Why This Matters

Modern coding agents—whether Antigravity, Claude Code, Cursor, or Codex—operate in a tight **context-observe-act-verify loop**. Every turn sends a prompt window containing system instructions, repository rules, selected code slices, and the user's task specification to a finite-capacity LLM. When engineers treat that context window as an unbounded dumping ground, three production failures appear immediately:

1. **Rule Drift & Contradiction:** Global user preferences collide with repository `AGENTS.md` conventions or language-specific rules (such as `.gemini/rules/*.md` or `.cursor/rules/*.mdc`). Without deterministic precedence, the agent obeys stale global defaults or loads irrelevant Go rules while editing Python files.
2. **Context Rot ("Lost in the Middle"):** Dumping entire 2,000-line files into the prompt crowds out the relevant 30-line function, inflates latency and token cost, and causes the model to miss invariants buried in the middle of irrelevant boilerplate.
3. **Garbage-In Task Prompts:** Sending `"fix this broken thing"` with no target files, constraints, or verification command forces the agent to guess scope, burn turns exploring, and declare success without passing any check.

Context engineering treats the prompt window like an operating-system working set: resolve rules deterministically by scope, slice and rank code snippets to fit a strict token budget, and reject underspecified task briefs before execution begins.

---

## 2. Core Mental Model

### 2.1 The Context Assembly Pipeline

Before an agent invokes a model or edits a file, a deterministic pre-flight pipeline assembles three inputs into one bounded prompt packet:

```text
  [Global Rules]     [AGENTS.md]     [.gemini/rules/*.md]
         \                |                  /
          +--------> merge_repo_rules <-----+ (glob-matched to target_paths)
                          |
                          v
  [Candidate Slices] ---> pack_context(max_tokens) ---> [Prompt Working Set]
                          ^
                          |
  [TaskSpec] -------> audit_task_spec() (blocks vague/unscoped prompts early)
```

### 2.2 Hierarchical Rule Precedence (`GLOBAL < WORKSPACE < SCOPED`)

Antigravity, Cursor, and `AGENTS.md`-compatible harnesses layer instructions from broad to narrow:

| Scope | Typical Source | Activation Condition | Precedence Rank |
| --- | --- | --- | --- |
| `RuleScope.GLOBAL` | `~/.gemini/GEMINI.md` | Always active | `0` (lowest) |
| `RuleScope.WORKSPACE` | `AGENTS.md`, `CLAUDE.md` | Always active | `1` |
| `RuleScope.SCOPED` | `.gemini/rules/*.md`, `.cursor/rules/*.mdc` | Active iff any `target_path` matches `globs` | `2` (highest) |

In `merge_repo_rules(rules, target_paths)`:
- Normalize paths and globs by converting `\` to `/` and stripping leading `./`.
- `GLOBAL` and `WORKSPACE` rules are always active. A `SCOPED` rule is active only when `target_paths` is non-empty and at least one target path matches at least one `fnmatchcase` glob in `rule.globs` (supporting `**/*.ext` tail matching and basename matching when a pattern has no `/`). Non-matching `SCOPED` rules go into `ignored_rules`.
- Sort active and ignored rules deterministically by `(SCOPE_PRECEDENCE[scope], priority, normalized_source_path, rule_id)`.
- Iterate `applied_rules` in ascending order: each directive key in `rule.directives` overwrites earlier values and records `sources_by_key[key] = rule.rule_id`. Free-form `rule.instructions` are concatenated in order, deduplicating exact repeats while keeping the first occurrence.

### 2.3 Token Budgeting, Line Slicing & Relevance Ranking

Tokenizers are expensive to ship as hard dependencies, so offline pre-flight packers use a deterministic character estimator: `estimate_tokens("") == 0`, and for non-empty text `max(1, math.ceil(len(text) / 4))` (roughly four characters per token).

Large files should never enter the working set whole. `slice_file_lines(path, text, start_line, end_line, ...)` validates `1 <= start_line <= end_line`, rejects empty text or `start_line > len(lines)` with `ValueError`, clamps `end_line` to `len(lines)`, and extracts only the requested `1`-indexed inclusive line range.

`pack_context(candidates, query, *, max_tokens, active_paths=())` scores each `CodeSlice` deterministically:
- Tokenize `query` and `f"{slice.path}\n{slice.content}"` into unique lowercase tokens (`[a-z0-9_]+`, length $\ge 2$). Let `matched_terms` be the sorted intersection.
- Compute:
  `score = (100.0 if pinned else 0.0) + (15.0 if modified else 0.0) + (5.0 if opened else 0.0) + (10.0 if norm_path in active_set else 0.0) + 3.0 * len(matched_terms)`
- Sort candidates by `(-score, estimated_tokens, normalized_path, start_line, end_line)`.
- Greedily select non-redundant slices while `total_tokens + estimated_tokens <= max_tokens`. Two slices on the same normalized path are **redundant** if their line intervals overlap (`max(a.start_line, b.start_line) <= min(a.end_line, b.end_line)`) or if their stripped `content` is non-empty and identical. Redundant or over-budget slices go to `dropped`; if a `pinned=True` slice is dropped for budget, set `pinned_overflow=True`.

### 2.4 Concrete Trace

Suppose `max_tokens = 20`, `query = "pack_tokens budget"`, and `active_paths = ["src/token_budget.py"]`:
1. `pinned` (`AGENTS.md`, lines `1..10`, 16 chars $\rightarrow$ 4 tokens): `score = 100.0`. Selected (`total = 4`).
2. `mod_hit` (`src/token_budget.py`, lines `10..30`, `modified=True`, in `active_paths`, matches `"budget"`, `"pack_tokens"`, 38 chars $\rightarrow$ 10 tokens): `score = 15 + 10 + 3*2 = 31.0`. Fits (`4 + 10 = 14 <= 20`). Selected.
3. `overlap_dup` (`src/token_budget.py`, lines `20..40`, `opened=True`): scores `31.0`, `start_line=20 <= 30` overlaps `mod_hit` $\rightarrow$ dropped as redundant.
4. `too_big` (`src/huge.py`, `pinned=True`, 150 tokens): `score = 106.0`, exceeds `max_tokens=20` $\rightarrow$ dropped and sets `pinned_overflow=True`.

### 2.5 Auditing Task Specifications (`audit_task_spec`)

Before spending agent turns, `audit_task_spec(spec)` checks five crisp conditions on `TaskSpec`:
- `"missing-scope"`: `spec.target_paths` is empty and `spec.prompt` contains no path or source filename hint (e.g., `dir/file` or `*.py`/`*.go`/`*.rs`/`*.ts`/`*.md`/`*.yaml`/`*.json`).
- `"missing-acceptance-check"`: `spec.acceptance_checks` is empty and `spec.prompt` contains no verification word (`test`, `tests`, `assert`, `pytest`, `unittest`, `verify`, `lint`, `check`, `pass`).
- `"missing-constraints"`: `spec.constraints` is empty.
- `"vague-prompt"`: `prompt` has fewer than `6` word tokens, OR contains a vague word (`fix`, `improve`, `better`, `clean`, `cleanup`, `refactor`, `broken`, `something`, `stuff`, `things`) while either `target_paths` or `acceptance_checks` is empty.
- `"ambiguous-pronoun-reference"`: `target_paths` is empty and `prompt` contains dangling pronouns (`this`, `that`, `it`, `they`, `them`).

Score is `max(0, 100 - 25 * len(issues))`, `passed = (len(issues) == 0)`, and `spec_quality` is `"ready"` (`0` issues), `"needs-clarification"` (`1` issue), or `"ambiguous"` ($\ge 2$ issues), with one actionable suggestion string per issue.

### Failure Modes & Edge Cases

- **Empty `target_paths` with `SCOPED` rules:** Scoped rules must land in `ignored_rules` rather than applying unconditionally.
- **Zero or negative `max_tokens`:** `pack_context` raises `ValueError`.
- **Huge pinned slices:** Never exceed `max_tokens`; drop the slice and flag `pinned_overflow=True`.
- **Substring false positives in spec auditing:** Tokenize words (`[a-z0-9_]+`) so `"testing"` or `"git"` does not falsely match `"it"`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 20-01
```

Open `work/20-01/context_pack.py` (dataclasses `RuleScope`, `SCOPE_PRECEDENCE`, `RuleDocument`, `MergedRuleSet`, `CodeSlice`, `ScoredSlice`, `ContextPack`, `TaskSpec`, `TaskAuditReport` are provided) and implement:
1. **`merge_repo_rules(rules, target_paths=()) -> MergedRuleSet`**
2. **`estimate_tokens(text: str) -> int`**
3. **`slice_file_lines(path, text, start_line, end_line, *, pinned=False, modified=False, opened=False) -> CodeSlice`**
4. **`pack_context(candidates, query, *, max_tokens, active_paths=()) -> ContextPack`**
5. **`audit_task_spec(spec: TaskSpec) -> TaskAuditReport`**

Run the automated test suite:
```bash
./learn test 20-01
./learn test 20-01 --solution
```

---

## 4. Further Reading

- [*Out of the Tar Pit*](../../../papers/out-of-the-tar-pit.md) — Why minimizing state and scoping complexity is essential for both human and agent reasoning.
- [*Shannon Information Theory*](../../../papers/shannon-information-theory.md) — Framing context windows as bounded-capacity channels where signal-to-noise ratio determines output quality.
- [*Production Debugging & Profiling Playbook*](../../../guides/debugging-playbook.md) — Isolating minimal reproducers and context before touching code.
- Anthropic, *"Building Effective Agents"* & Antigravity `AGENTS.md` / `.gemini/rules/` conventions — Practical patterns for hierarchical rules and minimal context packing.
