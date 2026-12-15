# Lesson 06-06: Distributed Transactions (2PC) & Outbox Pattern

**Track:** `06-distributed-systems` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 105 min

> Reference: lesson 05-01 (write-ahead logs) and 06-05 (Raft) — 2PC reuses the same idea: a decision is durable before it is acted on.

---

## 1. Why This Matters

Single-database transactions are easy. The moment one logical transaction spans two services or two stores, there is no local `COMMIT` that atomically touches both — and the naive dual-write (`update DB, then publish message`) can lose or duplicate work on every crash.

Two established answers:

- **Two-Phase Commit (2PC):** a coordinator asks every participant to *prepare* (durably promise it can commit), then logs one global decision and tells everyone to follow it.
- **Transactional Outbox + Saga:** commit local state *and* an outbox row in one local transaction; a relay publishes rows at-least-once. Cross-service flows become a chain of local transactions with compensations instead of one global transaction.

## 2. Core Mental Model

```text
                    Phase 1: prepare / vote
  Coordinator ── Prepare(xid, ops) ──▶ Participant A   (fsync prepare, vote YES)
              ── Prepare(xid, ops) ──▶ Participant B   (fsync prepare, vote YES)
              ── Prepare(xid, ops) ──▶ Participant C   (vote NO ───────────────┐
              WAL: append "prepare"      │                                      │
                    Phase 2: decision (logged BEFORE it is sent)                ▼
  any NO  ──▶ WAL: append "abort"  ──▶ Rollback(xid) everywhere ──▶ ErrAborted
  all YES ──▶ WAL: append "commit" ──▶ Commit(xid) everywhere
                                       ▲ decision durable first: a crash here
                                         is finished by Recover(log, parts)
```

**The blocking window.** Between voting YES and learning the decision, a participant is *prepared*: it holds locks/resources and can neither commit nor abort unilaterally. If the coordinator crashes in that window, participants block until it recovers and replays its WAL. That is 2PC's fundamental availability cost — safety (everyone agrees) is bought with a window of unavailability. Presumed-abort / presumed-commit optimizations and cooperative recovery shrink the window but never remove it; Raft-replicated coordinators (06-05) hide it behind leader election.

**Recovery rules (coordinator WAL).** Per xid, replay decides from the *last* `commit`/`abort` record:

- Decision = `commit` → `Commit(xid)` on every named participant not already committed.
- Decision = `abort`, or *prepare-only* (coordinator died before deciding) → `Rollback(xid)` on every participant still prepared.

All finish-actions are idempotent, so `Recover` can run any number of times. Participants named in the WAL but missing from the recovery map are skipped silently. In this lesson the WAL is an in-memory append-only `[]LogRecord` slice; crash simulation = discard the `Coordinator` object and call `Recover(coordinator.LogCopy(), parts)`. A production WAL would fsync the decision record before sending any Phase-2 message.

**Outbox relay.** `ExecuteWithOutbox` adds the event only after a fully successful 2PC commit, so "state changed" and "event exists" are atomic. `Relay` publishes pending rows in insertion order, marks each sent only *after* publish succeeds, and stops at the first failure. Delivery is therefore **at-least-once**: if publish actually landed but the ack was lost (the ambiguous failure), the next relay republishes — consumers must deduplicate by event ID. Ordering is preserved because relay never skips a failed row.

**Saga limits.** A saga (choreography or orchestration via `RunSaga`) gives up atomicity: each step is a local transaction, and "undo" is a *compensating* action that semantically reverses it (refund, cancel shipment) — it cannot erase history, may itself fail (collected in `SagaError.CompensationErrors`), and there is an unavoidable window where earlier steps are visible but uncompensated. Use 2PC/XA when participants share one trust/availability domain and atomicity is mandatory; use outbox+saga across service boundaries where blocking is unacceptable.

Edge cases to honour: prepare/commit/rollback are idempotent (retry-safe); `Status` precedence is committed > prepared > aborted > unknown; a commit failure mid-Phase-2 does not revoke the logged decision — `Execute` returns the wrapped first error and `Recover` finishes the rest; a saga failing at step 0 compensates nothing.

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 06-06
```

Open `work/06-06/twopc.go` and implement (package `twopc`, stdlib only):

1. **Types:** `ErrNotImplemented`, `ErrAborted`; `Op{Key string; Value []byte}`; `TxState` (`StateUnknown`, `StatePrepared`, `StateCommitted`, `StateAborted`) with `String()`; `Participant` interface (`Prepare(xid string, ops []Op) bool`, `Commit(xid string) error`, `Rollback(xid string) error`, `Status(xid string) TxState`); `LogRecord{Type, XID string; Participants []string}` with `Type` ∈ `{"prepare","commit","abort"}`.
2. **`MemParticipant`** — exported `Data map[string][]byte`, `AppliedLog []string` (xids in apply order); `NewMemParticipant()`; `SetFailPrepare(bool)` (Prepare votes no and records aborted); `FailNextCommit()` (next `Commit` errors once, applies nothing, stays prepared); `Get(key)`.
   - `Prepare`: failPrepare → record aborted, return `false`; already prepared/committed → `true` (idempotent); already aborted → `false`; else store a deep copy of ops and return `true`.
   - `Commit`: already committed → `nil`; not prepared → error; else apply ops (copying values), mark committed, append to `AppliedLog`.
   - `Rollback`: idempotent `nil`; discards prepared ops, records aborted, never undoes a commit.
3. **`Coordinator`** — exported `Log []LogRecord`, `NewCoordinator()`, `LogCopy()` (deep copy).
   - `Execute(xid, parts map[string]Participant, ops []Op) error`: log `prepare` (sorted names) → prepare all in sorted order → any `false`: log `abort`, roll back all (best effort), return `ErrAborted` → all yes: log `commit` **first**, then commit each (continue past failures, return the first wrapped error).
   - `ExecuteWithOutbox(xid, parts, ops, outbox *Outbox, ev OutboxEvent) error`: `Execute`; only if it returns `nil`, `outbox.Add(ev)`; return the `Execute` error otherwise.
4. **`Recover(log []LogRecord, parts map[string]Participant) RecoveryReport`** with `{CommittedXIDs, AbortedXIDs []string (sorted); Actions int}` — last decision per xid wins; prepare-only ⇒ abort; commit every not-yet-committed named participant, roll back every still-prepared one; `Actions` counts successful finish-actions; missing participants are skipped.
5. **`Outbox`** — `OutboxEvent{ID, Topic string; Payload []byte; Sent bool}`; `NewOutbox()`, `Add` (copy, `Sent=false` forced), `Pending()` (unsent copies, insertion order), `MarkSent(id) bool`, `Len() int`, `Relay(publish func(topic string, payload []byte) error) (int, error)` (stop at first failure, return count sent so far).
6. **`RunSaga(steps []SagaStep) error`** — `SagaStep{Name string; Action, Compensate func() error}`; run in order, on failure at step *i* compensate steps *i−1…0* in reverse and return `*SagaError{FailedStep string; Err error; CompensationErrors []error}` (implements `error`); success → `nil`.

Run the automated test suite:

```bash
./learn test 06-06
./learn bench 06-06 --solution   # optional: BenchmarkExecute2PC, BenchmarkOutboxRelay
```

## 4. Further Reading

- Kleppmann, *Designing Data-Intensive Applications*, Ch. 9 — atomic commit, 2PC blocking, sagas and the outbox pattern by name.
- Gray & Reuter, *Transaction Processing: Concepts and Techniques* — the original 2PC / presumed-abort treatment.
- Garcia-Molina & Salem, "Sagas" (SIGMOD 1987) — long-lived transactions and compensation.
- microservices.io, "Transactional outbox" pattern notes — relay polling/CDC publication specifics.
