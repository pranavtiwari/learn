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

## 4. Lesson `README.md` Pedagogy, Depth & Self-Containment Standard

Every lesson `README.md` (`curriculum/<track-id>/<nn>-<slug>/README.md`) is the **primary first-principles textbook** for that unit—never a terse exercise prompt or outline.

### The Self-Containment Rule (Golden Test)
A learner must be able to understand the domain from first principles **and** pass 100% of `tests/` using **only** `README.md` and `starter/`—without ever reading `tests/` or `solution/`.
- Every formula, binary/wire/on-disk layout, state-machine transition, tie-breaking rule, validation rule, and error/exception contract asserted by `tests/` **must** be explicitly documented in `README.md`.
- If a test expects a specific behavior (e.g., big-endian `uint32` framing, truncating torn tails, `ValueError` on `eps < 0`, returning `(0, 0, false)` when not Leader), state it unambiguously in `README.md`.

### Target Depth by Difficulty Tier
- **`L1`–`L2` lessons:** typically **120–180 lines**
- **`L3`–`L4` lessons:** typically **150–250+ lines**
- **No skeleton READMEs:** Do **not** ship thin `< 100`-line READMEs, bullet-only summaries without intuition, undefined equations, or specs that defer details to `tests/` or `starter/`. Every paragraph must carry real technical substance (a mechanism, invariant, trade-off, or contract)—never generic fluff.

### Reference Quality Benchmarks
Match the depth, clarity, diagrams, edge-case rigor, and API precision of these flagship lessons:
- [Lesson 06-05: Raft Consensus (`go`, L4)](../curriculum/06-distributed-systems/05-raft-consensus/README.md)
- [Lesson 09-03: Multi-Head Causal Self-Attention & Transformer Block (`python`, L3)](../curriculum/09-ai-systems/03-transformer-block/README.md)

### Mandatory Sections & Template

````markdown
# Lesson <ID>: <Title>

**Track:** `<track-id>` | **Difficulty:** <L1 (Foundations) | L2 (Builder) | L3 (Systems Engineer) | L4 (Staff / Principal)> | **Language:** <Python | Go | Rust> | **Est. Time:** <N> min

**Paired Paper:** *(if listed in `PATH_PAPERS.md`)* [*<Paper Title>*](../../../papers/<paper>.md) (<Authors, Venue Year>)
> Reference: *(optional)* Link relevant field guides in `../../../guides/` (e.g., `latency-numbers.md`, `crypto-decision-table.md`).

---

## 1. Why This Matters
Write 2–3 focused paragraphs grounded in reality:
- Name real production systems that rely on this mechanism (e.g., `etcd`, RocksDB, PostgreSQL, SwissTable, GPT/vLLM).
- Explain the underlying hardware, network, numerical, or security constraint (e.g., cache-line misses, torn writes, padding oracles, softmax overflow, tail amplification).
- Show concretely how naive approaches fail in production and what invariants this lesson establishes.

---

## 2. Core Mental Model

Break the explanation into clear `###` subsections that build from first principles:

### <Core Mechanism / Format / Mathematical Formulation>
- Build the design step-by-step from primitives.
- For equations (LaTeX), define **every** variable and explain the *intuition* behind each term (e.g., why scale by $1/\sqrt{d_k}$, why compare `LastLogTerm` before `LastLogIndex`).
- For wire/on-disk formats, specify exact byte offsets, widths, endianness, checksum coverage, and sentinel values.
- Include **1–2+ clean ASCII diagrams** (`text` fenced blocks) illustrating memory/packet layouts, state transitions, or dataflow pipelines.

### Worked Example / Step-by-Step Trace
- Walk through a concrete, small numerical, byte-level, or multi-step state trace showing initial state -> intermediate steps -> final output so the learner can verify understanding by hand before coding.

### Complexity & Design Trade-offs
- State time and space complexity clearly.
- Contrast with alternative designs ("Why X over Y", e.g., Robin Hood probing vs. separate chaining, Pre-LN vs. Post-LN, backward-shift deletion vs. tombstones) and note when *not* to use this design.

### Failure Modes & Edge Cases
- Explicitly enumerate every subtle trap, boundary input, tie-breaker, overflow/underflow hazard, concurrency race, and invalid-input behavior verified by `tests/` (e.g., empty inputs, `None` values, wraparound, duplicate messages, slice aliasing, `eps == 0`).

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start <id>
```

Open `work/<id>/<entry_file>` (and state any provided starter helpers or constants so the learner knows what is already built). Implement:
1. **`<Type / Function / Method Signature>`** — complete contract: parameter meanings, return value(s), invariants, mutability/concurrency rules, and exact error/exception behavior.
2. *(Repeat for every public symbol tested by `tests/`.)*

Run the automated test suite *(and benchmarks if provided)*:
```bash
./learn test <id>
./learn bench <id>
```

---

## 4. Further Reading
- 3–5 curated references (link local `../../../papers/*.md` and `../../../guides/*.md` first, plus primary papers, RFCs, or authoritative chapters), each with a 1-line note explaining what the reader gains from it.
````

### Anti-Patterns to Avoid
- **Thin or bullet-only `## 2. Core Mental Model`:** Listing buzzwords instead of deriving *how* and *why* the mechanism works.
- **Unexplained formulas or magic constants:** Writing an equation or bitmask without explaining where every constant comes from and what breaks if it is wrong.
- **Underspecified contracts:** Leaving tie-breakers, return shapes, error types, or edge-case behavior (`None`, empty input, wraparound) implicit so learners must guess from `tests/`.
- **Missing worked trace:** Jumping straight from abstract theory to function signatures without a concrete example to trace by hand.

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

1. **Lesson `README.md` Self-Containment & Depth Audit:**
   - Cross-check every test in `tests/` against `README.md`: confirm every formula, wire/on-disk format, tie-breaker, edge case, and error condition asserted in `tests/` is explicitly documented in `README.md`.
   - Confirm `README.md` meets tier depth expectations (~120–180 lines for `L1`–`L2`, ~150–250+ lines for `L3`–`L4`), includes real-world motivation, 1–2+ ASCII diagrams, a worked step-by-step trace, complexity/trade-offs, a `### Failure Modes & Edge Cases` subsection, complete API/error contracts, and annotated further reading.
2. Update `curriculum/lesson_plan.json`:
   - Set the unit's `"status"` to `"published"`.
   - Set `"readme_path"` to `"curriculum/<track-id>/<nn>-<slug>/README.md"`.
   - Ensure metadata (`slug`, `title`, `level`, `language`, `estimated_minutes`, `prerequisites`, `summary`) matches `lesson.yaml` exactly.
3. Regenerate all navigation docs and validate the plan:
   ```bash
   ./learn sync-indexes
   python3 tools/sync_github_backlog.py --sync-roadmap
   python3 tools/sync_github_backlog.py --dry-run
   ```
4. Verify progressive hints work at every level:
   ```bash
   ./learn hint <id> --level 1
   ./learn hint <id> --level 2
   ./learn hint <id> --level 3
   ```
5. Verify the reference solution passes 100% of tests (and benchmarks, if present):
   ```bash
   ./learn test <id> --solution
   ./learn test --all --solution
   ```
6. Verify the starter code compiles/imports cleanly and fails tests cleanly with `TODO` errors (no syntax errors):
   ```bash
   ./learn start <id> --force
   ./learn test <id>
   ```
7. Ensure `work/` and `.learn-progress.json` are not staged (`git status`), and reference `Closes #<N>` in the commit/PR so the backlog issue closes automatically on merge.
