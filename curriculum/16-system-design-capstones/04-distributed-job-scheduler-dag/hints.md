# Hints for 16-04: Distributed Job Scheduler & Workflow Orchestrator

## Level 1 — Atomic DAG Validation and Cycle Detection

- Validate the whole `jobs` slice in `SubmitDAG` **before** mutating `s.jobs`:
  - Reject empty IDs (`ErrInvalidState`) or duplicate IDs within the batch or already present in `s.jobs` (`ErrDuplicateJob`).
  - Verify every `dep` in `job.DependsOn` exists in either the batch map or `s.jobs` (`ErrUnknownDependency`).
  - Run a 3-color DFS (`0=unvisited, 1=visiting, 2=visited`) over the combined adjacency graph. Seeing a `1` neighbor means a cycle (`ErrCycleDetected`).
- After validation passes, insert every new job: set `StateReady` if all dependencies are already `StateSucceeded` (or `len(DependsOn) == 0`), otherwise `StatePending`, and populate `s.dependents[dep]`.

## Level 2 — Monotonic Fencing Tokens and Lease Lifecycle

- Always call `s.reapExpiredLocked(nowMs)` at the top of `Poll` so expired leases return to `StateReady` (or `StateDeadLetter`) before selecting ready work.
- Pick the ready job with `state == StateReady && nextReadyAtMs <= nowMs` having the lexicographically smallest `ID` so scheduling order is deterministic.
- In `Poll` and `Heartbeat`, reject `leaseTTLMs <= 0` (`Poll` returns `Lease{}, false`; `Heartbeat` returns `ErrInvalidState`).
- In `Heartbeat`, `Complete`, and `Fail`, distinguish **stale token** (`token > 0 && token <= job.lastToken` when not running, or `0 < token < job.lease.Token` while running -> `ErrStaleFenceToken`), **invalid/fabricated token** (`token == 0` or `token > current/last token` -> `ErrInvalidState`), **wrong worker** (`ErrWrongWorker`), and **expired lease** (`nowMs >= job.lease.ExpiresAtMs` -> `ErrLeaseExpired`).
- In `FencedSink.Write`, check `if prev, seen := s.highest[key]; seen && token < prev { return ErrStaleFenceToken }` before recording `(value, token)`.

## Level 3 — Exponential Backoff, DLQ, and Replay

- Track `MaxRetries` as additional retries *after* attempt 1 (so total attempts before DLQ = `MaxRetries + 1`).
- On `Fail` or lease expiration in `reapExpiredLocked`:
  - Clear `job.lease = nil` and record `job.lastError`.
  - If `job.attempts <= job.spec.MaxRetries`: set `job.state = StateReady` and compute `backoff := job.spec.BackoffMs << (job.attempts - 1)`, `job.nextReadyAtMs = failureTime + backoff` (where `failureTime` is `nowMs` for `Fail` and `lease.ExpiresAtMs` for lease expiration, so lazy reaping inside `Poll` matches eager reaping at expiry).
  - Else: set `job.state = StateDeadLetter`.
- On `Complete`: set `job.state = StateSucceeded`, clear `job.lease`, and scan `s.dependents[jobID]`. Any `StatePending` dependent whose dependencies are all `StateSucceeded` becomes `StateReady` with `nextReadyAtMs = nowMs`.
- On `ReplayDLQ(jobID, nowMs)`: verify `job.state == StateDeadLetter` (else `ErrNotInDLQ`), reset `attempts = 0`, `lastError = ""`, `nextReadyAtMs = nowMs`, and move to `StateReady` if all dependencies succeeded (else `StatePending`).
