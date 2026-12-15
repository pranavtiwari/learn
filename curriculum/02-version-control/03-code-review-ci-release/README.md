# Lesson 02-03: Code Review, CI Pipelines & Release Engineering

**Track:** `02-version-control` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 60 min | **Prerequisites:** 02-02 (Branching, Rebasing, Bisect & History Recovery), 00-02 (Testing foundations)

---

## 1. Why This Matters

Merging code is not the end of engineering — it is the moment automation has to earn its keep:

- **Code review + CI** is the gate: every change must be validated before it lands, not after it breaks production.
- **Conventional Commits** turn human-written messages into a machine-readable contract (`type(scope): description`), so a release can be *derived* from history instead of hand-written each time.
- **Semantic Versioning (SemVer)** makes that derivation a promise to consumers: a breaking change is a major bump, a feature is minor, a fix is patch. No guessing about what a version jump means.
- **Merge queues** keep `main` green under high commit velocity. Instead of every PR testing against a possibly-stale base (and landing broken combinations), pending commits are tested speculatively *in batches in landing order*.
- **Reproducible artifacts + provenance manifests** close the loop: a release tarball whose SHA-256 digests are recorded in a sorted manifest can be verified bit-for-bit later — tampering or corruption is detectable, not debatable.

This lesson builds that whole pipeline locally and deterministically: parse commits → compute the bump → render the changelog → simulate the merge queue → digest the artifacts.

---

## 2. Core Mental Model

### Conventional Commits

Header format (first line):

```text
type[(scope)][!]: description
```

- `type` is required and must match `[a-z]+` (e.g. `feat`, `fix`, `perf`, `revert`, `docs`, `chore`, `refactor`); anything else raises `ValueError`.
- `(scope)` is optional free text naming the affected area (`feat(api): ...`); absent scope is `None`, an empty scope is invalid.
- `!` before the colon marks a **breaking change** without needing a footer.
- `description` is required and non-empty.
- After an optional blank line, the rest of the message is the `body`. A body/footer line starting with `BREAKING CHANGE:` also marks the commit breaking — check *any* line, not just the first body line.

```text
feat(api)!: drop v1 token endpoint

BREAKING CHANGE: clients must send Authorization: Bearer <token>
```

### SemVer Bump Rules

Given a set of parsed commits, the bump is the maximum implied severity:

| Condition | Bump | Example transition |
|---|---|---|
| any breaking commit | `major` | `1.2.3` → `2.0.0` |
| else any `feat` | `minor` | `1.2.3` → `1.3.0` |
| else any `fix` / `perf` / `revert` | `patch` | `1.2.3` → `1.2.4` |
| else (docs/chore only, or empty) | `none` | unchanged |

Breaking beats feature: one `feat!` in a sea of fixes is still `major`. Versions are strict `MAJOR.MINOR.PATCH` (`^\d+\.\d+\.\d+$`); `v1.2.3`, `1.2`, and `1.2.x` are `ValueError`, as is an unknown bump string. Major/minor bumps reset all lower components to zero.

### Changelog Generation

Render `# {version}` (plus ` ({date})` when a date is given), then at most four sections **in this fixed order**, omitting empty ones:

1. `### Breaking Changes` — breaking commits only (any type).
2. `### Features` — non-breaking `feat` commits.
3. `### Fixes` — non-breaking `fix` and `perf` commits.
4. `### Other Changes` — everything else non-breaking (`docs`, `chore`, `refactor`, `revert`, …).

A commit appears in exactly one section. Bullets preserve input order and are `- {description}`, or `- **{scope}:** {description}` when a scope exists. The document ends with a trailing newline.

### Merge Queues: Speculative Batching + Bisect-on-Fail

A merge queue processes pending commits **in order**, in chunks of `batch_size` (default 5). Each chunk is tested once:

- **Pass** → the whole chunk merges; one test run covered many commits.
- **Fail** → split the chunk in half (left half first) and test each half recursively, until singletons: a passing singleton merges, a failing singleton is rejected.

This is speculative batching with bisect-on-failure: the happy path costs ⌈n / batch_size⌉ test runs, and a bad commit hiding in a batch is isolated in O(log batch_size) extra runs instead of rejecting the whole batch or testing serially.

```text
pending: [c1 c2 c3 c4 c5] [c6 c7 ...]        batch_size = 5
             │  test batch 1
             ├─ PASS ──────────────────────► merge c1..c5        (1 run)
             │
             └─ FAIL ─► test [c1 c2] ─ PASS ─► merge c1 c2
                        test [c3 c4 c5]
                          ├─ FAIL ► test [c3] ─ PASS ─► merge c3
                          ├─ test [c4 c5] ─ PASS ─► merge c4 c5
                          └─ (a failing singleton would be rejected)
```

`batches_tested` counts *every* `batch_passes` call, including sub-batches and singleton re-tests at the leaves of a split (the parent batch's failure is not reused as a singleton result). `batch_size < 1` is a `ValueError` before any test runs; empty pending merges/rejects nothing with 0 batches tested. Processing is depth-first, left-half first, so merged/rejected order matches queue order.

### Reproducible Artifacts & Provenance

`artifact_digest(data)` is the SHA-256 hex digest. `build_manifest(artifacts)` returns `{name: digest}` with keys **sorted**, so the same artifact set always produces the identical manifest regardless of insertion order — that determinism is what makes a manifest a trustworthy provenance record. `verify_manifest(manifest, artifacts)` is exact: the key sets must match and every digest must match, so a tampered byte, a missing file, or an extra file all return `False`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 02-03
```

Open `work/02-03/release.py` and implement (stdlib only, pure functions):

1. `@dataclass(frozen=True) ConventionalCommit(type, scope, breaking, description, body="")` and `parse_conventional_commit(message)` per §2 — `ValueError` on bad type, missing colon, empty scope, or empty description.
2. `semver_bump(commits)` — major/minor/patch/none per the table (breaking > feat > fix/perf/revert > none).
3. `parse_version(v)` — strict `^\d+\.\d+\.\d+$` → `(major, minor, patch)`, else `ValueError`.
4. `next_version(current, bump)` — apply a bump (`none` returns `current`); unknown bump/endpoints raise `ValueError`.
5. `generate_changelog(version, commits, date="")` — header + ordered, non-empty sections with scoped bullets; trailing newline.
6. `@dataclass(frozen=True) MergeQueueResult(merged, rejected, batches_tested)` and `simulate_merge_queue(pending, batch_passes, batch_size=5)` — speculative chunks, recursive left-first halving on failure, singleton merge/reject; `batch_size < 1` raises `ValueError`.
7. `artifact_digest(data)`, `build_manifest(artifacts)` (sorted keys), and `verify_manifest(manifest, artifacts)` (exact key + digest match).

Run the automated test suite:

```bash
./learn test 02-03
```

---

## 4. Further Reading

- The Conventional Commits specification (conventionalcommits.org) — the full header/footer grammar, including `BREAKING CHANGE:` footers.
- Semantic Versioning 2.0.0 (semver.org) — the MAJOR.MINOR.PATCH rules and what "breaking" promises consumers.
- GitHub merge queues documentation — speculative batching and required checks in hosted CI, the production version of §2's simulator.
- NIST SHA-256 / FIPS 180-4 — the hash behind artifact digests and provenance manifests.
