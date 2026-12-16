# Hints for 11-05: Exactly-Once Checkpointing, State Backends & CDC

## Level 1 — Mental Model: The Cut, Not the Copy

- A barrier does not snapshot "now"; it snapshots a *cut* — per input, everything before that input's barrier, nothing after. State and offsets in one snapshot must describe the same cut or replay double-applies records.
- Post-barrier records on an input that already delivered the barrier are buffered, not dropped and not applied early. Records on inputs that have not delivered it are still pre-barrier.
- Crash = volatile state and uncommitted sink output vanish; the durable source log and the last snapshot remain. Restore + replay must regenerate the lost prefix exactly.

## Level 2 — Algorithm & Format Guidance

- Keep a global arrival-ordered event log (records *and* barriers). Replay walks it in order, skipping records whose offset is inside the snapshot cut and barriers already completed, re-running alignment for the rest.
- Track per-input `processed` prefix length. Snapshot offsets are exactly that prefix at barrier completion; buffered records are the per-input suffix.
- Durable files share one recipe: frame payload with length + CRC32, write temp file in the same directory, fsync file, rename, fsync directory. Load validates magic, exact length, and CRC before trusting anything.
- WAL reads stop at the first bad record: short length, oversized length, short payload/CRC, CRC mismatch, or malformed payload all end the prefix silently (nil error).

## Level 3 — Concrete Pseudocode & Pitfalls

- Alignment core:
  ```text
  on record(input, offset, key, delta):
      if offset < processed[input]: skip            // dedup after restore
      if barrierPending && barrierSeen[input]: buffer.append(...)
      else: apply(key, delta); processed[input] = offset+1
  on barrier(input, id):
      validate id (== pending, or > lastCompleted when starting; not seen on input)
      barrierSeen[input] = true
      if all inputs seen: saveSnapshot(state, processed, outputs);
                          clear pending; for r in buffered: apply(r)
  ```
- Pitfall: releasing buffered records *before* persisting the snapshot breaks rollback — persist first, then release.
- Pitfall: `Crash` must roll `Outputs()` back to the snapshot's committed outputs. `Restore` resets the send-side source counters to 0 — the snapshot offsets become only the dedup horizon (`processed`), not the next send offset — and any `Restore` error (load failure or offset/input-count mismatch, validated before mutating state) must leave the pipeline crashed.
- Pitfall: validate a barrier's admissibility *before* appending it to the durable log; a rejected barrier written to the log would poison every later crash/replay. If the snapshot save fails at completion, keep the barrier pending-complete so re-delivering it retries the save.
- Pitfall: making `Apply` advance `lastApplied` for invalid/duplicate events corrupts resume; only a successfully applied event advances it. Delete of a missing key is still an applied event.
