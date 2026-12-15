# Lesson Authoring Guidelines

This guide defines the mandatory structure, pedagogy, test-harness contracts, and verification workflow for authoring any new lesson from the 18-track curriculum backlog (`curriculum/lesson_plan.json` and GitHub issues `[<id>] <title>`).

Every agent and human contributor **must** follow these conventions so lessons integrate seamlessly with `./learn`, `./learn sync-indexes`, `tools/sync_github_backlog.py`, and CI (`.github/workflows/evaluate.yml`).

---

## 1. Source of Truth & Scope Alignment

Before writing any code, inspect:
1. **`curriculum/lesson_plan.json`** — look up the unit entry by `id` (e.g., `05-03`).
2. **The corresponding GitHub issue** (`[<id>] <title>`) — confirm any extra context or acceptance criteria.

Your lesson **must** match `curriculum/lesson_plan.json` on:
- `id`, `slug`, `track`, `level` (`L1`–`L4`), `language` (`python`, `go`, `rust`, or `c`), `estimated_minutes`, and `prerequisites`
- `learning_objectives` (concepts the learner builds/verifies)
- `deliverable` (the concrete artifact implemented in `starter/` and `solution/`)

Do **not** invent new track IDs, rename slugs, or introduce cycles into `prerequisites`.

---

## 2. Canonical Directory Layout

Every lesson lives in a self-contained directory under `curriculum/<track-id>/<nn>-<slug>/`, where `<nn>` is the two-digit unit suffix of `id`:

```text
curriculum/<track-id>/<nn>-<slug>/
├── lesson.yaml     # Metadata parsed by tools/learn.py and tools/generate_indexes.py
├── README.md       # First-principles reading material + exercise specification
├── hints.md        # Exactly 3 progressive hints (`## Level 1`, `## Level 2`, `## Level 3`)
├── starter/        # Clean starter files copied into `work/<id>/` by `./learn start`
├── tests/          # Automated grading suite (kept strictly separate from starter/)
├── solution/       # Idiomatic reference implementation passing 100% of tests/
└── bench/          # Optional Python benchmarks (`bench_*.py`)
```

### How `./learn` Isolates Directories
- `./learn start <id>` copies `starter/` into gitignored `work/<id>/`.
- `./learn test <id>` runs `tests/` against `work/<id>/`.
- `./learn test <id> --solution` runs `tests/` against `solution/` (never copies `solution/` into `work/`).
- Because learners only receive `starter/`, **never** place test helpers, grading fixtures, or solution logic inside `starter/` unless intentionally part of the starter API.

---

## 3. `lesson.yaml` Schema & Flat-YAML Rule

`tools/learn.py` uses a zero-dependency stdlib fallback parser (`parse_simple_yaml`) when `PyYAML` is not installed. Therefore, `lesson.yaml` **must strictly use flat single-line key/value pairs and inline lists**:

```yaml
id: 05-03
slug: lsm-trees-memtables-sstables
title: "LSM-Trees, Memtables & SSTables"
track: 05-storage-systems
level: L3
order: 15
language: go
estimated_minutes: 105
prerequisites: [05-01, 01-07]
tags: [storage, databases, lsm-tree, memtable, sstable, compaction]
summary: "Build a sorted Log-Structured Merge-Tree engine with a skiplist memtable, immutable SSTables, sparse indexes, and leveled compaction."
```

### Rules for `lesson.yaml`
- **Required fields:** `id`, `slug`, `title`, `track`, `level`, `order`, `language`, `estimated_minutes`, `prerequisites`, `tags`, `summary`.
- **Single-line strings only:** Quote `title` and `summary` in double quotes. Never use multiline YAML (`|`, `>`), nested maps, or anchors.
- **Inline lists:** Format `prerequisites` and `tags` as single-line `[item1, item2]` arrays (use `[]` when empty).
- **Avoid `#` inside unquoted values:** `parse_simple_yaml` strips `#` comments on each line.
- **`order` field:** Pick an integer that respects prerequisite ordering in `PATH_SEQUENTIAL.md` (every prerequisite should appear earlier than the lesson itself).

---

## 4. `README.md` Pedagogy & Structure Standard

Keep `README.md` concise (~60–120 lines), practical, and grounded in first principles—no filler. Follow the standard 4-section structure used by existing lessons:

```markdown
# Lesson <ID>: <Title>

**Track:** `<track-id>` | **Difficulty:** <L1 (Foundations) | L2 (Builder) | L3 (Systems Engineer) | L4 (Staff / Principal)> | **Language:** <Python | Go | Rust> | **Est. Time:** <N> min

> Reference: *(optional)* Link relevant files in `../../../guides/` or `../../../papers/`.

---

## 1. Why This Matters
- Connect the mechanism to real production systems (e.g., PostgreSQL, RocksDB, Raft, SwissTable, GPT).
- Explain the core hardware, algorithmic, or failure-mode constraint motivating the design.

---

## 2. Core Mental Model
- Explain invariants, wire/on-disk formats, or state transitions clearly.
- Include at least one clean ASCII diagram (`text` fenced block) for layouts, byte formats, or state shifts.
- State edge cases and failure modes explicitly so the spec is unambiguous.

---

## 3. Hands-On Exercise

Start your workspace:
\`\`\`bash
./learn start <id>
\`\`\`

Open `work/<id>/<entry_file>` and implement:
1. Exact function/method/type signatures and behavioral contracts.
2. Error conditions, edge cases, and concurrency/durability guarantees.

Run the automated test suite:
\`\`\`bash
./learn test <id>
\`\`\`

---

## 4. Further Reading
- 2–4 primary sources (classic papers, RFCs, textbooks, or engineering talks; cross-link `../../../papers/*.md` when available).
```

---

## 5. Progressive `hints.md` Standard

`./learn hint <id> --level <1|2|3>` parses `hints.md` by splitting on `(?m)^##\s+` (`re.split(r"(?m)^##\s+", text)` in `tools/learn.py`).

### Strict Rules for `hints.md`
1. Use a single `# Hints for <id>: <Title>` H1 header at the top.
2. Include **exactly 3** `##` headings—no extra `##` sections anywhere else in the file:
   - `## Level 1 — <Mental Model / Data Representation>` (high-level nudge without giving away code)
   - `## Level 2 — <Algorithm / Edge-Case Guidance>` (step-by-step invariant or format breakdown)
   - `## Level 3 — <Concrete Pseudocode / Subtle Pitfalls>` (short pseudocode or critical corner case; never paste the full solution)
3. Put any subheadings inside a hint at `###` or deeper so they do not alter the `##` count.

---

## 6. Language-Specific Harness Contracts (Zero External Dependencies)

All lessons **must** run using only the language standard library so `./learn` works offline with zero third-party package installation.

### Python (`python`, 3.9+ stdlib only)
- **Starter & Solution:**
  - Start files with `from __future__ import annotations` and full type annotations.
  - Raise `NotImplementedError("TODO: implement <symbol>")` in every unimplemented starter method/function.
  - Keep imports strictly to the Python standard library.
- **Tests (`tests/test_*.py`):**
  - Executed by `tools/learn.py` via `python3 -m unittest discover -s <lesson>/tests -v` with `PYTHONPATH=<target_dir>` and `cwd=<target_dir>`.
  - Use `unittest.TestCase` only (never `pytest`-only fixtures or decorators).
  - Name test files `test_<module>.py` so `unittest discover` picks them up.
- **Optional Benchmarks (`bench/bench_*.py`):**
  - Run via `./learn bench <id> [--solution]` with `PYTHONPATH=<target_dir>`.

### Go (`go`, 1.22+ stdlib only)
- **CRITICAL — Flat Single-Directory Layout:**
  `run_go_tests` in `tools/learn.py` stages a temporary directory by copying:
  - `go.mod` (from `target_dir`, `starter/`, or `<lesson>/`)
  - `target_dir.glob("*.go")`
  - `tests_dir.glob("*_test.go")`
  Subpackages inside `starter/`, `solution/`, or `tests/` are **not** copied by `glob("*.go")`. Put all Go source files in the top level of `starter/` and `solution/`, and all test files in the top level of `tests/` using the same `package` name.
- **Zero External Dependencies:**
  `starter/go.mod` must specify only the module name and Go version (e.g., `module learn/<slug>\n\ngo 1.22`), with no `require` dependencies.
- **Starter Stubs:**
  Starter files must **compile cleanly** (`go build`) out of the box and fail tests cleanly via explicit errors (`errors.New("TODO: ...")`) or `panic("TODO: ...")`. Never leave syntax errors or undefined types in `starter/`.
- **Benchmarks:**
  Include `Benchmark*(b *testing.B)` functions in `tests/*_test.go` to support `./learn bench <id> [--solution]` (`go test -bench=. -benchmem -run=^$ ./...`).

### Rust (`rust`, stdlib-only Cargo crate)
- **Cargo Crate Layout:**
  `run_rust_tests` copies the entire `target_dir` (`starter/` or `solution/`) into a temporary staging directory, overlays `tests/` into `<stage>/tests/`, and runs `cargo test -- --nocapture`.
  - Both `starter/` and `solution/` must contain matching `Cargo.toml` (with zero `[dependencies]` crates) and `src/lib.rs` (plus any modules under `src/`).
  - Place integration tests in `tests/*.rs` importing from the crate name defined in `Cargo.toml`.
- **Starter Stubs:**
  Starter code must compile cleanly with `cargo test --no-run` using `todo!("implement ...")` in unimplemented bodies.
- **CI Note:**
  `.github/workflows/evaluate.yml` currently sets up Python and Go. The first PR adding a Rust lesson **must** also add a Rust toolchain step (e.g., `dtolnay/rust-toolchain@stable`) to `.github/workflows/evaluate.yml`.

---

## 7. Test Suite Quality Standards

Tests in `tests/` are the grading contract for learners and CI:
1. **Public API only:** Test only documented types, methods, functions, and observable side effects. Do not inspect private attributes (`_buckets`, internal fields) unless explicitly specified in `README.md`.
2. **Deterministic:** Seed every PRNG (`random.Random(42)`, `rand.New(rand.NewSource(42))`) so tests never flake.
3. **Hermetic & isolated:** Use `tempfile.TemporaryDirectory` / `t.TempDir()`, bind servers to `127.0.0.1:0` (ephemeral ports), never touch the network, and never write outside temp directories.
4. **Fast:** Aim for `< 2s` per lesson suite (`< 5s` even for concurrency/simulation stress tests).
5. **Comprehensive coverage:** Include:
   - Basic happy-path behavior & `None`/empty/zero-value edge cases
   - Boundary and error-handling cases (corrupted bytes, invalid inputs, closed resources, timeouts)
   - Core invariant or adversarial tests (e.g., forced hash collisions, torn-write crashes, padding-oracle attacks, network partitions, or differential tests against a simple reference model like Python `dict` / sorted slice)

---

## 8. Starter vs. Solution Parity

- Every public class, struct, function, method signature, and error type documented in `README.md` and exercised by `tests/` **must** exist with identical names and signatures in both `starter/` and `solution/`.
- `solution/` should be clean, readable, idiomatic, and well-commented on non-obvious invariants—modeling the engineering craft taught in Track `00`.

---

## 9. Synchronization, Verification & PR Checklist

When completing a lesson for issue `#<N>` (`[<id>] <title>`):

1. Update `curriculum/lesson_plan.json`:
   - Set the unit's `"status"` to `"published"`.
   - Set `"readme_path"` to `"curriculum/<track-id>/<nn>-<slug>/README.md"`.
   - Ensure metadata (`slug`, `title`, `level`, `language`, `estimated_minutes`, `prerequisites`, `summary`) matches `lesson.yaml` exactly.
2. Regenerate all navigation docs and validate the plan:
   ```bash
   ./learn sync-indexes
   python3 tools/sync_github_backlog.py --sync-roadmap
   python3 tools/sync_github_backlog.py --dry-run
   ```
3. Verify progressive hints work at every level:
   ```bash
   ./learn hint <id> --level 1
   ./learn hint <id> --level 2
   ./learn hint <id> --level 3
   ```
4. Verify the reference solution passes 100% of tests (and benchmarks, if present):
   ```bash
   ./learn test <id> --solution
   ./learn test --all --solution
   ```
5. Verify the starter code compiles/imports cleanly and fails tests cleanly with `TODO` errors (no syntax errors):
   ```bash
   ./learn start <id> --force
   ./learn test <id>
   ```
6. Ensure `work/` and `.learn-progress.json` are not staged (`git status`), and reference `Closes #<N>` in the commit/PR so the backlog issue closes automatically on merge.
