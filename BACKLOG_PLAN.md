# Backlog Audit & Resolution Plan

_Audited 2026-12-16 against `curriculum/lesson_plan.json`, `./learn doctor`, CI (`evaluate.yml`), and live GitHub issues (`pranavtiwari/learn`)._

## Execution log — 2026-12-16 (Phase 0 + 1 + Phase 4 scoping done)

- **Phase 0 ✅** Pulled `origin/main` (`479893d`); deleted empty local `11-05` placeholder dirs; closed **26 stale issues** (24 published-unit issues + batches #96 L3-C, #100 L3-G) with pointers to `dde9897`/`8795cd2`; ticked finished waves in #107 and recorded the Rust prerequisite as done there.
- **Phase 1 ✅** Installed Rust locally via rustup (minimal profile); `./learn doctor` → cargo OK; `./learn test 03-01 --solution` and `10-01 --solution` PASS locally. Swapped `status:blocked-rust` → `status:ready` on #101 (L3-H), #102 (L3-I), #106 (L4-D).
- **Phase 4 scoping ✅ (owner-approved)** Added to `lesson_plan.json` + `tracks.yaml`: Track 04 gap units `04-07` (#110) and `04-08` (#111); new **Track 19 — User Experience, HCI & Developer Experience** (`19-ux-hci`) with `19-01`–`19-06` (#112–#117). Ran live sync: created label `track:19-ux-hci`, milestones Track 18 (#19) and Track 19 (#20), and the 8 new unit issues. Commented scoping on #108 (kept open for CDN/mTLS/firewall stretch items) and closed #109 as converted to Track 19. Created Track-18 batch umbrella **#118** (`status:ready`).
- **Regenerated:** `./learn sync-indexes` (incl. new `tracks/19-ux-hci.md` via `TRACK_TITLES` in `tools/generate_indexes.py`), `ROADMAP.md`, `BOOK.md` (20 modules / 118 lessons / 83 published / 35 planned), README track table.
- **Current state:** `Plan validated: 20 tracks, 118 units (83 published, 35 planned)`; dry-run `issues_to_create=0, skipped_existing=35`. Open GitHub issues: **43** = 35 planned units + batches #98/#101/#102/#104/#106/#118 + tracker #107 + stretch #108. Next: Phase 2 authoring (L3-E #98 ∥ Track-18 #118 → L3-H #101 → L3-I #102 → L4-B #104 → L4-D #106), then Track 19 / `04-07`/`04-08` units.

## 1. Inventory — what the backlog actually is

61 open GitHub issues decompose into **four different problems**, only one of which is "lessons to write":

| Category | Count | Detail |
|---|---|---|
| **A. Real planned lessons** | 27 units / 27 issues | Every planned unit in `lesson_plan.json` has exactly one open `[XX-YY]` issue (sync dry-run: `issues_to_create=0, skipped_existing=27`). 40 learner-hours (2,400 min); by language: Rust 12, Python 8, Go 7; by level: L3 13, L4 8, L2 5, L1 1. |
| **B. Stale issues (already published)** | 24 unit issues + 2 batch issues | Units are `published` in the plan and CI-green, but issues were never closed: publish commits `dde9897`/`8795cd2` only closed batch issues #94/#95/#99/#103/#105. Close in Phase 0. |
| **C. Umbrella trackers** | #107 (+ open batches #96, #98, #100, #101, #102, #104, #106) | #107's Wave 1–2 checkboxes are stale (done: L3-A/B/C/D/F/G, L4-A/C). #96 (L3-C) and #100 (L3-G) are fully published → close. #98, #101, #102, #104, #106 are the live authoring batches. |
| **D. New-scope proposals** | #108, #109 | Not in `lesson_plan.json` at all. Need a scope decision before any authoring (Phase 4). |

**Minor drift found while auditing**
- Track 18 milestone does not exist on GitHub (dry-run: `milestones_to_create=1`; labels OK).
- `BOOK.md` front matter/chapters say 79 published — stale vs. the plan's 83 (crypto 08-04/06/07/08 flipped to published in `dde9897`). Regenerate after Phase 0/2.
- `curriculum/11-data-streaming/05-checkpointing-state-cdc/{starter,solution,tests}/` are empty untracked dirs (slug actually matches the plan). Delete locally; author 11-05 into that path.
- Local checkout is 1 commit behind `origin/main` (`479893d`). `git pull` first.
- Rust batches are labelled `status:blocked-rust`, but CI already installs Rust (`.github/workflows/evaluate.yml:24-25`). The block is **local only**: `./learn doctor` → `cargo MISS`. Nothing is technically blocked in CI.

## 2. Category B — stale issues to close (Phase 0, no authoring)

Verified published + CI `success` on `dde9897`/`8795cd2` (`./learn test --all --solution` in `evaluate.yml`). Close with a one-line pointer to the publishing commit:

- **Units (24):** #11 `01-07`, #15 `02-05`, #24 `04-04`, #25 `04-05`, #26 `04-06`, #27 `05-03`, #28 `05-04`, #29 `05-05`, #33 `06-04`, #37 `07-03`, #38 `07-04`, #40 `08-04`, #42 `08-06`, #43 `08-07`, #44 `08-08`, #65 `13-03`, #66 `13-04`, #72 `15-01`, #80 `16-04`, #83 `17-02`, #84 `17-03`, #85 `17-04`, #86 `17-05`, #92 `18-06`
- **Batches (2):** #96 `L3-C`, #100 `L3-G` (all member units published)
- **Root cause → fix:** publishing commits must carry `Closes #<unit>` per unit (as `8795cd2` correctly did for L4), not only batch issues. Add this to the per-lesson checklist below.
- **Tracker hygiene:** tick off finished waves in #107 and re-label/close it when only Wave-3 + Phase-4 items remain; create the missing **Track 18 milestone** by running the sync live (it is idempotent — all 27 planned issues already exist, so it will only create that one milestone).

## 3. Category A — the 27 planned lessons, dependency-ordered

No planned unit depends on an unpublished unit outside the waves below (DAG checked against `prerequisites`). Existing GitHub batches (#98 L3-E, #101 L3-H, #102 L3-I, #104 L4-B, #106 L4-D) already encode most of this; Track 18 has **no batch umbrella** — create one (e.g. `L2/L3 Track-18 Observability`, #87–#91, #93).

### Wave A — ready now (all prerequisites published)

| Unit | Issue | Level/Lang | Prereq |
|---|---|---|---|
| 11-01 Columnar format · 11-02 Mini-Kafka · 16-01 Wire-protocol/schema | #54, #55, #77 | L3 Go | 05-01 / 06-03 / 04-01 — **batch L3-E (#98), `status:in-progress`** |
| 18-01 Metrics/PromQL | #87 | L1 Python | 01-02 — **unblocks all of Track 18** |
| 03-03 Event loops · 03-04 CPU caches · 03-05 Allocators/GC | #18, #19, #20 | L3 Rust | 03-01/03-02 — **batch L3-H (#101), blocked only on local cargo** |
| 10-02 Bytecode VM · 10-03 Type checking | #50, #51 | L3 Rust | 10-01 — **batch L3-I (#102), blocked only on local cargo** |
| 07-05 Chaos Eng. · 09-05 LLM inference · 15-05 Local-first sync | #39, #46, #76 | L4 Go/Python | all published — in L4-B (#104) but **independent of L3-E**, can ship before it |

### Wave B — after Wave A

11-04 (#57, needs 11-01) · 11-03 (#56, needs 11-02) · 10-04 (#52, needs 10-02+10-03) · 12-01/12-02/12-04 (#59/#60/#62, need 03-04 — rest of L3-H) · 18-02/18-03/18-04 (#88/#89/#90, need 18-01)

### Wave C — capstone/L4 tail

11-05 (#58, needs 11-03) · 10-05 (#53, needs 10-03) · 12-03 (#61) + 12-05 (#63, need 12-01) — **batch L4-D (#106)** · 18-05 (#91, needs 18-04) · 18-07 (#93, needs 18-02) · remainder of **L4-B (#104)** once L3-E lands

## 4. Execution plan

### Phase 0 — Housekeeping (≈30 min, no code)
1. `git pull`; delete the empty `05-checkpointing-state-cdc` dirs.
2. Run `python3 tools/sync_github_backlog.py` (live) → creates the Track-18 milestone only.
3. Close the 26 stale issues in §2 with a pointer comment; update #107 checkboxes; swap #96/#100 are already closed by then.
4. Regenerate `BOOK.md` counts/statuses and re-run `./learn sync-indexes` + `--dry-run` (expect: validation clean, `issues_to_create=0`).

### Phase 1 — Unblock Rust (≈15 min)
1. Install rustup locally (`./learn doctor` → cargo OK). CI needs no change (already `dtolnay/rust-toolchain@stable`, `evaluate.yml:24`).
2. Sanity: `./learn test --all --solution` locally (mirrors CI).
3. On #101/#102/#106: swap `status:blocked-rust` → `status:ready` (or `in-progress` on pickup, per #107 workflow) with a pickup comment + branch name (`feat/l3-h-rust-os-hardware`, `feat/l3-i-rust-compilers`, `feat/l4-d-rust-gpu-lsp`).

### Phase 2 — Author in batch PRs (existing convention from #107)
Order: **L3-E (#98)** and **Track-18 batch (new)** in parallel (Go + Python, no shared files) → **L3-H (#101)** → **L3-I (#102)** → early L4-B units (07-05/09-05/15-05 can go any time). Suggested branch names are in each batch issue.

**Per-lesson SOP** (from `AGENTS.md`/`CONTRIBUTING.md` — non-negotiable):
1. Read `guides/lesson-authoring-guidelines.md`; match `lesson_plan.json` exactly (`id`, `slug`, `track`, `level`, `language`, `estimated_minutes`, `prerequisites`, objectives, deliverable). Zero external deps; deterministic/hermetic tests (`127.0.0.1:0`, seeded PRNGs, temp dirs).
2. Create `curriculum/<track>/<nn>-<slug>/{lesson.yaml,README.md,hints.md,starter/,tests/,solution/}`. Flat `lesson.yaml`; exactly 3 `## Level N` headings in `hints.md`; Go files flat in `starter/` with `go.mod`; Rust identical `Cargo.toml`+`src/` in starter/solution, tests in `tests/*.rs`.
3. Starter compiles, fails cleanly with `TODO` errors; solution passes 100%.
4. Verify: `./learn test <id> --solution` · `./learn start <id> --force && ./learn test <id>` · `./learn hint <id> --level 1|2|3`.
5. Publish: `./learn sync-indexes` → set `"status":"published"` + `readme_path` in `lesson_plan.json` → `python3 tools/sync_github_backlog.py --sync-roadmap && --dry-run` → `./learn test --all --solution`.
6. Commit/PR with **`Closes #<unit>` for every unit + the batch issue** (the §2 lesson). Update #107 checkboxes as batches land.

### Phase 3 — L4 tail
L4-B remainder (11-03 → 11-05 after L3-E) and L4-D (#106: 12-03, 12-05, 10-05 after L3-H/L3-I). Then close #107.

### Phase 4 — Scope decisions for #108 / #109 (needs owner call, then plan-first)
Neither proposal is in `lesson_plan.json`; the sync tooling only creates issues from the plan, so units must be added there first (then `--dry-run`/live sync creates the issues + labels automatically).

- **#108 Networking topics:** ~80% already published as Track 04 (`04-01`…`04-06`) + `08-04` (TLS). Genuine gaps: HTTP/3-QUIC, WebSockets/SSE, IP/subnet/NAT/MTU, socket exhaustion/`TIME_WAIT`, CDN/edge caching, mTLS/firewalls, terminal debugging (`dig`/`ss`/`tcpdump`/`curl -v`). **Recommended:** expand Track 04 by ≤2 units (limit is 8/track; currently 6) — e.g. `04-07` real-time & HTTP/3 framing streams, `04-08` socket-limits & network debugging lab — and fold CDN/mTLS items into Tracks 08/07 units if wanted. Alternative: a standalone Track 19 (5–8 units) duplicating Track 04 — not recommended.
- **#109 UX/HCI module:** entirely new scope. **Recommended:** new Track 19 (add to `curriculum/tracks.yaml` + plan + `BOOK.md`), lessons as zero-dep code labs reusing Track 15 machinery — e.g. latency-budget/perceived-performance profiler, UI-state completeness checker (empty/loading/partial/error), Fitts/Hick target-and-choice analyzer over the DOM from `15-04`, accessibility auditor (contrast, focus order, ARIA rules), and a CLI/API error-message (DX) linter. Needs approval of topic list + language (Python fits Track 15) before units are written into the plan.

## 5. Definition of done for the whole backlog

- [ ] 0 stale open issues: every `[XX-YY]` issue is either planned-and-open or closed-published; batches #96/#98/#100/#101/#102/#104/#106 and tracker #107 closed as their units publish.
- [ ] `lesson_plan.json`: 110/110 published (or a revised total if Phase 4 adds units), `--dry-run` clean, Track-18 milestone exists.
- [ ] `./learn doctor` cargo OK; `./learn test --all --solution` green locally and in CI.
- [ ] `BOOK.md`, `ROADMAP.md`, indexes regenerated; #108/#109 either converted to planned units or closed as wontfix/stretch with a pointer.
