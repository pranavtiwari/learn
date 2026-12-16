# 13-03: Zero-Downtime Schema Migrations (Expand-and-Contract & Dual-Write Verification)

**Track:** `13-simulation-verification` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 75 min

---

## 1. Why This Matters

In a production database serving rolling deploys across dozens of stateless application instances, you cannot stop traffic, run a blocking `ALTER TABLE ... RENAME COLUMN full_name TO first_name`, and upgrade every binary at the exact same millisecond. During every deploy window, **legacy `v1` servers** and **new `v2` servers** execute concurrently against the same live storage engine. Worse, DDL operations like rewriting a 500 GB table under an `ACCESS EXCLUSIVE` lock stall every incoming read and write behind the lock queue, turning a routine column refactor into a site-wide outage.

The **Expand-and-Contract** (parallel change) pattern replaces a single breaking schema cutover with a state machine of small, backward-compatible phases: expand the schema additively, enable bidirectional dual-writes, backfill historical rows in throttled batches, verify parity with shadow reads, switch the live read path, and only drop the legacy schema once rollback is no longer needed.

Teams who improvise this lifecycle instead of enforcing its invariants hit three classic production disasters: stale background backfills overwriting newer `v2` updates, deleted records resurrecting after cutover because tombstones were lost, and irreversible data corruption discovered *after* dropping the old column. Building the migration orchestrator from scratch locks down every version guard, tombstone rule, and transition gate.

---

## 2. Core Mental Model

### Migration State Machine & Transition Guards

The `Orchestrator` transitions strictly one phase at a time via `Advance(target)`, with explicit safety gates before `ShadowRead`, `Cutover`, and `Contract`:

```text
  [Idle] ──► [Expand] ──► [DualWrite] ──► [Backfill] ──► [ShadowRead] ──► [Cutover] ──► [Contract]
                            ▲                 │               │               │
                            └─────────────────┴── Rollback ───┴── Rollback ───┘
                                              (disallowed once Contracted)
```

| Phase | `v1` Writes (`WriteV1`/`DeleteV1`) | `v2` Writes (`WriteV2`/`DeleteV2`) | `Read()` Source | Entry Guard / Invariant |
| :--- | :--- | :--- | :--- | :--- |
| `Idle` / `Expand` | Legacy only | Rejected (`ErrInvalidTransition`) | Legacy | Additive new columns/store; `v1` unaffected |
| `DualWrite` | Legacy + New | New + Legacy | Legacy | All new mutations keep both schemas synchronized |
| `Backfill` | Legacy + New | New + Legacy | Legacy | Keyset-paginated copy of historical rows |
| `ShadowRead` | Legacy + New | New + Legacy | Legacy (diffs New) | Requires `progress.Done` (`ErrBackfillIncomplete`) |
| `Cutover` | Legacy + New | New + Legacy | **New** | Requires zero `VerifyParity()` diffs (`ErrParityMismatch`) |
| `Contract` | Rejected (`ErrSchemaContracted`) | New only | New | Legacy map cleared; `Rollback` returns `ErrSchemaContracted` |

Notice how `Rollback(target)` protects availability: from `Backfill`, `ShadowRead`, or `Cutover`, operators can revert to any earlier phase `>= PhaseDualWrite` (and `< current`). Rolling back to `PhaseBackfill` resets `progress.Done = false` so historical data must be re-verified before advancing again.

### Why Version-Guarded Backfills Prevent Clobbering

Without per-row monotonic versions, an uncoordinated backfill races fatally with live traffic:

```text
t = 1  Backfill reads legacy["u1"] = ("Ada Old", version=1)
t = 2  App serves WriteV2("u1", "Ada", "Lovelace") -> newStore(v=2), legacy(v=2)
t = 3  Backfill blindly overwrites newStore["u1"] with stale ("Ada", "Old", v=1)!  <-- DATA LOSS
```

Assigning a strictly increasing `nextVer` (`1, 2, 3, ...`) under `mu` on every `WriteV1`, `DeleteV1`, `WriteV2`, and `DeleteV2` lets `BackfillBatch` enforce a lock-free compare-and-set rule per key:
- Copy `transform(legRec)` into `newStore` **only if** `key` is absent in `newStore` **or** `newRec.Version < legRec.Version`.
- Otherwise (`newRec.Version >= legRec.Version`), leave `newStore[key]` untouched and increment `progress.SkippedNewer`.

### Tombstones & Resumable Keyset Pagination

Two data-structure choices separate toy backfills from production-safe ones:

1. **Explicit `Deleted: true` tombstones:** If `DeleteV1` simply called `delete(legacy, key)` before `DualWrite`, or if a concurrent `DeleteV2` raced with a backfill worker holding an older snapshot, removing the map entry loses the causal delete version. Storing a versioned tombstone (`Deleted: true, Version: v`) lets both dual-writes and `BackfillBatch` propagate deletes (`progress.Tombstoned++`) and prevents zombie resurrection when `Read()` treats `rec.Deleted == true` as `(zero, false, nil)`.
2. **Sorted keyset pagination (`Cursor`):** `OFFSET/LIMIT` wastes $O(N^2)$ scan work and skips/duplicates rows under concurrent inserts. Sorting keys lexicographically and scanning keys `> Cursor` up to `batchSize` guarantees $O(N)$ total work and clean pause/resume across batches. Crucially, `Orchestrator` must track a separate `cursorSet bool` flag rather than treating `Cursor == ""` as "unset" — otherwise a legitimate empty-string key `""` processed in batch 1 leaves `Cursor = ""` and gets re-processed forever!

### Shadow-Read Verification & Repair

During `PhaseShadowRead`, `Read(key)` still returns the authoritative legacy result while comparing `transform(legacy[key])` against `newStore[key]` (updating `ShadowStats`: `Reads`, `Matches`, `Mismatches`, `LastDiffs`). `VerifyParity()` sweeps the full union of keys across `legacy` and `newStore` so `Advance(PhaseCutover)` fails with `ErrParityMismatch` if any drift exists. Because `BackfillBatch` is permitted in both `PhaseBackfill` and `PhaseShadowRead`, operators can call `ResetBackfillCursor()` followed by `BackfillBatch` to heal missing or stale (`new.Version < legacy.Version`) drift before retrying cutover.

### Failure Modes & Edge Cases

- **Empty key `""`:** Tracking `cursorSet bool` ensures key `""` is visited once in batch 1 and skipped in batch 2 (`key > ""`).
- **Strictly higher drift in `newStore`:** If `newStore[k].Version > legacy[k].Version`, `BackfillBatch` skips it (`SkippedNewer++`) rather than clobbering; `VerifyParity()` catches the value/version mismatch before cutover.
- **Transform round-trip assumption:** Default `SplitFullName` / `JoinFullName` splits on the first space (`strings.Cut(u.FullName, " ")`), assuming `FirstName` has no spaces.
- **Invalid `batchSize <= 0` or invalid phase calls:** Calling `BackfillBatch` outside `PhaseBackfill`/`PhaseShadowRead` returns `ErrInvalidTransition`; `ShadowRead` after `PhaseContract` returns `ErrSchemaContracted`.
- **Thread safety:** Concurrent `WriteV1`, `WriteV2`, `BackfillBatch`, and `Read` calls contend on overlapping keys and must be protected cleanly via `o.mu`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 13-03
```

Open `work/13-03/migration.go` and implement the methods on `Orchestrator` in pure stdlib Go:

1. **Lifecycle (`Advance`, `Rollback`):** Enforce single-step forward transitions (`Idle -> Expand -> DualWrite -> Backfill -> ShadowRead -> Cutover -> Contract`), gating `ShadowRead` on `progress.Done` (`ErrBackfillIncomplete`), gating `Cutover` on empty `VerifyParity()` (`ErrParityMismatch`), and clearing `legacy` on `Contract`. Restrict `Rollback(target)` to `PhaseDualWrite <= target < current` (returning `ErrSchemaContracted` once contracted) and reset `progress.Done = false` when rolling back to `PhaseBackfill`.
2. **Mixed-version mutations (`WriteV1`, `DeleteV1`, `WriteV2`, `DeleteV2`):** Increment `nextVer`, enforce phase rules (`WriteV1`/`DeleteV1` rejected after `Contract`; `WriteV2`/`DeleteV2` rejected before `DualWrite`), store versioned records/tombstones, and dual-write in both directions during `DualWrite..Cutover`.
3. **Resumable backfill (`BackfillBatch`):** Valid in `PhaseBackfill` and `PhaseShadowRead`; paginate sorted keys using `cursorSet` + `progress.Cursor`, apply the version guard (`!exists || newRec.Version < legRec.Version`), update `Processed`, `SkippedNewer`, `Tombstoned`, and `Done`, and return a copy of `BackfillProgress`.
4. **Reads & parity (`Read`, `ShadowRead`, `VerifyParity`):** Read from `legacy` (transformed) prior to `Cutover`, record shadow comparison during `PhaseShadowRead`, read from `newStore` in `Cutover`/`Contract`, ignore `Deleted` tombstones on `Read` return `(zero, false, nil)`, and sweep the union of keys in `VerifyParity()`.

Run the automated test suite:
```bash
./learn test 13-03
```

---

## 4. Further Reading
- [Debugging Playbook](../../../guides/debugging-playbook.md) — isolating state-machine drift, race conditions, and invariant violations in production systems.
- [Paper Distillation: Spanner](../../../papers/spanner.md) — how distributed databases support online schema changes at consistent timestamps without global stop-the-world locks.
- Martin Fowler & Pramod Sadalage, *Refactoring Databases: Evolutionary Database Design* — the original Expand-and-Contract (parallel change) methodology.
- GitHub Engineering, *gh-ost: GitHub's online schema migration tool for MySQL* — production triggerless backfill, throttling, and cutover verification.
