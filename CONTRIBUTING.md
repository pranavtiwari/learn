# Contributing a New Lesson

> Before authoring a lesson from the backlog, read the full [Lesson Authoring Guidelines](guides/lesson-authoring-guidelines.md) (and [AGENTS.md](AGENTS.md) if working as an AI coding agent).

Every lesson in `learn` is a self-contained directory under `curriculum/<track-id>/<nn>-<slug>/`:

```text
curriculum/<track-id>/<nn>-<slug>/
├── lesson.yaml     # Metadata used by `./learn` CLI and index generator
├── README.md       # First-principles reading material + exercise spec
├── hints.md        # Progressive hints (`## Level 1`, `## Level 2`, `## Level 3`)
├── starter/        # Clean starter files copied into `work/<id>/`
├── tests/          # Automated grading suite (kept separate from starter/)
└── solution/       # Clean, idiomatic reference solution
```

## Required `lesson.yaml` Fields

```yaml
id: 05-02
slug: bitcask-kv
title: "Bitcask Key-Value Store"
track: 05-storage-systems
level: L2                # L1 | L2 | L3 | L4
order: 6                 # Position in PATH_SEQUENTIAL.md
language: go             # python | go | rust | c
estimated_minutes: 75
prerequisites: [05-01]
tags: [storage, kv-store, compaction]
summary: "One-line summary shown in PATH_BY_LEVEL.md and `./learn info`."
```

## Verification Checklist Before Opening a PR

1. Run `./learn sync-indexes` to regenerate `PATH_SEQUENTIAL.md`, `PATH_BY_LEVEL.md`, and `tracks/*.md`.
2. Verify the reference solution passes 100% of tests:
   ```bash
   ./learn test <lesson-id> --solution
   ```
3. Verify the starter code fails cleanly (no syntax errors, clear `TODO` failures):
   ```bash
   ./learn start <lesson-id> --force
   ./learn test <lesson-id>
   ```
4. Update `curriculum/lesson_plan.json` (`"status": "published"` and `"readme_path"`), regenerate `ROADMAP.md`, and validate the plan:
   ```bash
   python3 tools/sync_github_backlog.py --sync-roadmap
   python3 tools/sync_github_backlog.py --dry-run
   ```
5. Reference `Closes #<issue-number>` in your commit/PR if closing a backlog issue.
