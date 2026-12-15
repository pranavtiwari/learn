# Hints for 06-06: Distributed Transactions (2PC) & Outbox Pattern

## Level 1 — Mental Model / Data Representation

Think in WALs, not RPCs. `Coordinator.Log` is a list of `LogRecord`s and each participant's prepared/committed/aborted maps are its local WAL — the in-memory stand-in for fsynced records. `Execute` is just: append `prepare`, collect votes, append `commit` or `abort`, then act on the decision. `Recover` forgets the old coordinator object entirely and re-derives the outcome from a copied log, finishing whatever the crash interrupted. The outbox is a table you append to in the same breath as committing; `Relay` is a separate loop that drains it.

## Level 2 — Algorithm / Edge-Case Guidance

### Per-participant state machine

- `Prepare`: committed→`true`, aborted→`false`, already prepared→`true` (keep original ops), `failPrepare`→record aborted + `false`, else store a deep copy and `true`.
- `Commit`: committed→`nil` (do not append `AppliedLog` twice); `FailNextCommit` armed→consume it, return error, change nothing; not prepared→error; else apply copies, mark committed, delete prepared, append xid once.
- `Rollback`: committed→`nil` no-op; otherwise delete prepared, mark aborted, `nil`.
- `Status` precedence: committed > prepared > aborted > unknown. Beware `prepared[xid] != nil` checks when ops may be empty — presence in the map is the signal.

### Coordinator and recovery

- Iterate participants in sorted-name order everywhere (votes, commits, log records) so behaviour is deterministic.
- On any `false` vote: log `abort` **before** rolling back, roll back *all* participants (best effort), return `ErrAborted`.
- On unanimous yes: log `commit` **before** the first `Commit` call. If a commit fails, keep going, remember only the first (wrapped) error — the decision stands.
- `Recover`: fold the log keeping the *last* commit/abort per xid and the union of participant names; xid with no decision record is aborted. Only count an action when you actually had to call `Commit`/`Rollback` and it succeeded; skip names missing from `parts`.

### Outbox and saga

- `Add` forces `Sent=false` and copies the payload; `Pending` returns copies so callers cannot mutate stored rows.
- `Relay` must stop at the first publish error and leave that row (and all after it) pending — never skip ahead, or ordering/at-least-once breaks.
- `RunSaga` compensates only *completed* steps, in reverse, collecting compensation errors into `SagaError.CompensationErrors` instead of aborting the rollback.

## Level 3 — Concrete Pseudocode / Subtle Pitfalls

```text
Execute(xid, parts, ops):
    names = sorted(keys(parts))
    appendLog({"prepare", xid, names})
    for name in names:
        if !parts[name].Prepare(xid, ops):
            appendLog({"abort", xid, names})          // decision durable first
            for n in names: parts[n].Rollback(xid)     // best effort
            return ErrAborted
    appendLog({"commit", xid, names})                  // ← crash-safe point
    firstErr = nil
    for name in names:
        if err := parts[name].Commit(xid); err != nil && firstErr == nil:
            firstErr = wrap(err)                       // decision stands; Recover finishes
    return firstErr

Recover(log, parts):
    decision[xid] = last "commit"/"abort" in log       // none ⇒ abort
    for xid sorted:
        if decision == commit and Status != Committed: Commit; Actions++ on success
        if decision == abort  and Status == Prepared:  Rollback; Actions++ on success
```

### Pitfalls

- Logging `commit` *after* calling participants' `Commit` destroys crash-safety: a crash in between leaves prepared participants blocked with no recoverable decision. Order matters more than anything in this lesson.
- `ExecuteWithOutbox` adds the event **only** when `Execute` returns `nil` — a commit that partially failed must not emit the event (recovery may still commit later; the caller retries).
- Ambiguous publish: a fake publisher that records delivery and *then* returns an error models a lost ack. `Relay` will republish on retry, so your test should count the duplicate rather than expect exactly-once.
- A saga step that fails must not be compensated itself — only steps before it completed successfully. Failure at step 0 ⇒ `SagaError` with zero compensation calls.
