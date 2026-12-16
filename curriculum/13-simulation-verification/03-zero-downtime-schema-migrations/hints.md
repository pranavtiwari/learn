# Hints for 13-03: Zero-Downtime Schema Migrations

## Level 1 — Phase Transitions and Dual-Write Gating

- Guard every state transition in `Advance(target)` so phases proceed in exact order:
  `Idle -> Expand -> DualWrite -> Backfill -> ShadowRead -> Cutover -> Contract`.
- Before entering `PhaseShadowRead`, verify `o.progress.Done == true` (return `ErrBackfillIncomplete` otherwise).
- Before entering `PhaseCutover`, call `o.verifyParityLocked()` and return `ErrParityMismatch` if any diff exists.
- Allow `Rollback(target)` back to `PhaseDualWrite`, `PhaseBackfill`, or `PhaseShadowRead` (`target >= PhaseDualWrite && target < o.phase`) only while `o.phase < PhaseContract`. Rolling back to `PhaseExpand` or `PhaseIdle` is disallowed (`ErrInvalidTransition`), and rolling back to `PhaseBackfill` resets `o.progress.Done = false`. Once contracted, reject both `Rollback` and `WriteV1`/`DeleteV1` with `ErrSchemaContracted`.

## Level 2 — Version-Guarded Backfill and Tombstones

- Maintain a single monotonic `version uint64` counter inside `Orchestrator` (protected by `sync.Mutex`) incremented on every `WriteV1`, `DeleteV1`, `WriteV2`, and `DeleteV2`.
- Keep deleted keys as tombstone structs (`Deleted: true`, `Version: v`) in both `legacy` and `newStore` until contract so both dual-writes and backfills agree on deletions.
- In `BackfillBatch(batchSize int)` (permitted in `PhaseBackfill` and `PhaseShadowRead` for repair backfills):
  1. Sort keys in `legacy` strictly greater than `o.progress.Cursor` (tracking a `cursorSet bool` flag so an empty key `""` is never skipped on the initial scan).
  2. Take at most `batchSize` keys.
  3. For each key `k`: look up `leg := o.legacy[k]` and `cur, ok := o.newStore[k]`.
     Only write `o.transform(leg)` into `o.newStore[k]` when `!ok || cur.Version < leg.Version`. Otherwise increment `o.progress.SkippedNewer`.
  4. Advance `o.progress.Cursor` to the last processed key (setting `cursorSet = true`); if all remaining keys were consumed in this batch, mark `o.progress.Done = true`.
- Note: `SplitFullName` / `JoinFullName` splits on the first space, assuming `FirstName` has no spaces.

## Level 3 — Shadow-Read Diffing and Parity Checks

- Compare two representations by normalizing existence/tombstones:
  - Both absent or both tombstoned -> match!
  - Legacy present (`!leg.Deleted`), new absent or tombstoned -> mismatch (`"missing or tombstoned in new store"`).
  - Legacy absent or tombstoned, new live -> mismatch (`"unexpected live record in new store"`).
  - Both live (`!leg.Deleted && !newRec.Deleted`): compare `expected := o.transform(leg)` against `actual := newRec` on `FirstName` and `LastName`.
- When `WriteV1` or `DeleteV1` runs during `PhaseBackfill` (or earlier in `PhaseDualWrite`), setting `newRec.Version = legRec.Version` ensures a concurrent or subsequent `BackfillBatch` sees `cur.Version >= leg.Version` and skips safely without clobbering newer updates.
- In `Read(key)`, read from `legacy` (via `shadowReadLocked` if in `PhaseShadowRead`) whenever `o.phase < PhaseCutover`, and directly from `newStore` whenever `o.phase >= PhaseCutover`.
