# Agent Instructions (`learn`)

This repository is a self-paced, first-principles software engineering curriculum (`./learn`) across 18 tracks and 103 learning units (`curriculum/lesson_plan.json`).

## Key References
- **Full Lesson Authoring Specification:** [guides/lesson-authoring-guidelines.md](guides/lesson-authoring-guidelines.md) *(read before authoring any lesson)*
- **Master Plan (Single Source of Truth):** [curriculum/lesson_plan.json](curriculum/lesson_plan.json)
- **Roadmap & Paper Reading Track:** [ROADMAP.md](ROADMAP.md), [PATH_PAPERS.md](PATH_PAPERS.md)
- **Contributor Workflow:** [CONTRIBUTING.md](CONTRIBUTING.md)
- **Test Harness & CLI:** [tools/learn.py](tools/learn.py)

## Non-Negotiable Rules When Creating Lessons

1. **Follow `curriculum/lesson_plan.json` & the GitHub issue:** Match the unit's `id`, `slug`, `track`, `level`, `language`, `estimated_minutes`, `prerequisites`, `learning_objectives`, and `deliverable`.
2. **Zero external dependencies:** Use only Python 3.9+ stdlib (`unittest`), Go 1.22+ stdlib (`go test`), or Rust stdlib (`cargo test`).
3. **Respect `./learn` harness constraints:**
   - **`lesson.yaml`:** Flat single-line key/value YAML and inline `[a, b]` lists only (no multiline blocks or nested maps; parsed by `parse_simple_yaml` in `tools/learn.py`).
   - **Go lessons:** Keep all `.go` and `*_test.go` files flat at the top level of `starter/`, `solution/`, and `tests/` (`run_go_tests` uses `glob("*.go")` / `glob("*_test.go")`). Put `go.mod` in `starter/`.
   - **Rust lessons:** Identical `Cargo.toml` + `src/` in `starter/` and `solution/`, integration tests in `tests/*.rs`. If adding the first Rust lesson, also add Rust setup to `.github/workflows/evaluate.yml`.
   - **`hints.md`:** Exactly three `## Level N — ...` headings and no other `##` headings (`./learn hint` splits on `(?m)^##\s+`).
4. **Starter vs. solution discipline:** `starter/` must compile/import cleanly and fail tests cleanly with `TODO` errors (`NotImplementedError` / `errors.New` / `todo!()`). `solution/` must pass 100% of `tests/`.
5. **Detailed, self-contained lesson `README.md`s:** Every lesson `README.md` must teach from first principles so a learner can pass 100% of `tests/` from `README.md` + `starter/` alone (never require reading `tests/` or `solution/`). Include: real-world motivation, complete formulas/wire formats with variable intuition, 1–2+ ASCII diagrams, a concrete worked step-by-step trace, complexity/trade-offs, a `### Failure Modes & Edge Cases` subsection, complete API/error contracts, and annotated further reading. Target **~120–180 lines (`L1`–`L2`)** or **~150–250+ lines (`L3`–`L4`)**; never ship thin `< 100`-line skeleton READMEs (match [06-05](curriculum/06-distributed-systems/05-raft-consensus/README.md) and [09-03](curriculum/09-ai-systems/03-transformer-block/README.md)).
6. **Deterministic, hermetic tests:** Seed PRNGs, use temp dirs and `127.0.0.1:0`, avoid network calls, and test public API contracts + invariants.
7. **Never commit workspace artifacts:** Keep `work/` and `.learn-progress.json` untracked.

## End-to-End Authoring Workflow

```bash
# 1. Create curriculum/<track-id>/<nn>-<slug>/{lesson.yaml,README.md,hints.md,starter/,tests/,solution/}
# 2. Mark status="published" and set readme_path in curriculum/lesson_plan.json
# 3. Sync indexes & roadmap, then validate the plan
./learn sync-indexes
python3 tools/sync_github_backlog.py --sync-roadmap
python3 tools/sync_github_backlog.py --dry-run

# 4. Verify starter fails cleanly, solution passes, and all 3 hint levels render
./learn start <id> --force && ./learn test <id>
./learn test <id> --solution
./learn hint <id> --level 1 && ./learn hint <id> --level 2 && ./learn hint <id> --level 3
./learn test --all --solution
```

Reference `Closes #<issue-number>` in your commit/PR when shipping a backlog unit.
