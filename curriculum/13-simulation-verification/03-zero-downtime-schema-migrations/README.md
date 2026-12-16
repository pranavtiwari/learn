# 13-03: Zero-Downtime Schema Migrations (Expand-and-Contract & Dual-Write Verification)

In a running production database serving rolling deploys, you cannot stop the world, run a blocking `ALTER TABLE ... RENAME COLUMN`, and flip every application server simultaneously. At any moment during a deploy, **old `v1` code** and **new `v2` code** run side by side against the same database.

The **Expand-and-Contract** (parallel change) pattern turns a breaking schema change into a sequence of small, backward-compatible transitions that allow safe rollback up until the final contract step.

## Learning Objectives
- Sequence expand, dual-write, backfill, read-cutover, and contract phases without lock contention or downtime.
- Implement resumable, rate-limited background backfills that preserve idempotency under concurrent writes.
- Verify parity between legacy and new representations via shadow-read diffing before cutover.

## Migration State Machine

```
  [Idle] ──▶ [Expand] ──▶ [DualWrite] ──▶ [Backfill] ──▶ [ShadowRead] ──▶ [Cutover] ──▶ [Contract]
                            ▲                 │               │               │
                            └─────────────────┴──── Rollback ─┴──── Rollback ─┘
                                              (only disallowed once Contracted)
```

| Phase | Legacy Write (`v1`) | New Write (`v2`) | Primary Read Source | Safe Invariant |
| :--- | :--- | :--- | :--- | :--- |
| `Idle` / `Expand` | Writes legacy | Rejected | Legacy | Additive schema change only; `v1` unaffected |
| `DualWrite` | Legacy + New | New + Legacy | Legacy | All **new** mutations stay synchronized in both schemas |
| `Backfill` | Legacy + New | New + Legacy | Legacy | Historical rows copied in keyset-paginated batches |
| `ShadowRead` | Legacy + New | New + Legacy | Legacy (compares New) | Inline/async diffing measures parity before cutover |
| `Cutover` | Legacy + New | New + Legacy | **New** | `v2` is live source of truth; reverse dual-write keeps `v1` rollback safe |
| `Contract` | Rejected | New only | New | Legacy columns/table dropped; no rollback possible |

## Why Backfills Corrupt Data Without Version Guards

Consider a naive backfill worker migrating `full_name` -> `(first_name, last_name)`:

```
t=1  Backfill Worker reads legacy row u1 = ("Ada Old", version=1)
t=2  App Server handles WriteV2("u1", "Ada", "Lovelace") -> writes new(v=2) and legacy(v=2)
t=3  Backfill Worker blindly UPSERTs stale snapshot ("Ada", "Old") into new table!  <-- DATA LOSS
```

Even without locks spanning reads and writes, you prevent stale backfill clobbering by storing a **monotonic version** on every write and enforcing a conditional compare-and-set guard in `BackfillBatch`:

- Copy legacy record into `newStore` **only if** no record exists in `newStore` for `key` **or** `newRec.Version < legRec.Version`.
- If `newRec.Version >= legRec.Version`, skip it (`SkippedNewer++`) so newer dual-writes (including delete tombstones!) are never overwritten.

## Deletes, Tombstones, and Resumable Keyset Pagination

1. **Delete tombstones:** Deleting a row by deleting its map entry from `legacy` while dual-writing causes a background backfill (or out-of-order check) to lose track of whether the row never existed or was deleted. Storing explicit `Deleted: true` tombstones with monotonic versions guarantees deletes propagate across dual-writes, backfills, and cutover without "zombie row resurrection".
2. **Keyset pagination (`cursor`):** Using `OFFSET/LIMIT` slows linearly as tables grow ($O(N^2)$ total scan work) and skips/duplicates rows when keys shift. Keyset pagination (`key > cursor` in sorted order, taking at most `batchSize` keys, tracking whether a cursor has been set so even an empty key `""` is never skipped) is $O(N)$ total work, pausable, and resumable across worker restarts.
3. **Transform round-trip assumption:** The default `SplitFullName` / `JoinFullName` pair splits on the first space and therefore assumes `FirstName` contains no spaces so `SplitFullName(JoinFullName(u))` preserves `FirstName` and `LastName`.

## What You Will Build

In `migration.go` (package `migrations`), implement:

- **Phase lifecycle (`Advance`, `Rollback`, `Phase`):** Strict state-machine validation gating `ShadowRead` on completed backfill (`ErrBackfillIncomplete`), gating `Cutover` on zero parity diffs (`ErrParityMismatch`), and dropping legacy state in `Contract` (`ErrSchemaContracted`). `Rollback(target)` only permits reverting to phases `>= PhaseDualWrite` (and `< current phase`) while not contracted; rolling back to `PhaseBackfill` resets `progress.Done = false`.
- **Mixed-version writers (`WriteV1`, `DeleteV1`, `WriteV2`, `DeleteV2`):** Monotonically versioned bidirectional dual-writes during transition phases.
- **Version-guarded keyset backfill (`BackfillBatch`, `ResetBackfillCursor`):** Throttled, resumable, idempotent batch migration handling inserts, updates, skips of newer versions, and delete tombstones. `BackfillBatch` is permitted in both `PhaseBackfill` and `PhaseShadowRead` so a repair backfill pass (e.g., after `ResetBackfillCursor()`) can heal drift before cutover.
- **Readers & parity verification (`Read`, `ShadowRead`, `ShadowStats`, `VerifyParity`):** Shadow-read diff tracking against legacy vs. new representations prior to cutover.

## Verification

```bash
./learn start 13-03
./learn test 13-03
```

Compare against [debugging-playbook.md](../../../guides/debugging-playbook.md) and online schema change design notes in [spanner.md](../../../papers/spanner.md).
