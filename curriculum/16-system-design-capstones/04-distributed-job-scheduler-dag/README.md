# 16-04: Distributed Job Scheduler & Workflow Orchestrator (Leases, DAGs & Dead-Letter Queues)

**Track:** `16-system-design-capstones` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 105 min

---

## 1. Why This Matters

Workflow orchestrators like Temporal, Apache Airflow, Dagster, and AWS Step Functions coordinate multi-step pipelines where downstream tasks must wait for upstream dependencies, crashed workers must yield locked jobs automatically, and poison-pill payloads must be quarantined instead of wedging the entire queue.

Reliable orchestration requires solving two classic distributed-systems hazards simultaneously. The first is **dependency scheduling**: ingesting a directed acyclic graph (DAG) atomically, rejecting cycles before any task enters the queue, and promoting downstream tasks only after *every* upstream dependency has succeeded. The second—and far subtler—hazard is **split-brain zombie workers**. In an asynchronous network, timeouts cannot distinguish a dead worker from a worker frozen in a 200 ms stop-the-world GC pause or network hiccup. If a scheduler re-dispatches a job after a lease expires, the original worker can wake up and overwrite external storage with stale data unless every lease carries a **monotonic fencing token** enforced by the downstream sink.

Implementing the scheduler state machine alongside a `FencedSink` from scratch connects graph algorithms, lease timing, exponential backoff, and fencing tokens into one concrete, deterministic model.

---

## 2. Core Mental Model

### Job State Machine & DAG Lifecycle

```text
                 SubmitDAG (atomic: cycle check + unknown-dep check)
                                │
                                ▼
  [Pending] ──(all deps succeeded)──▶ [Ready] ──(Poll, NextReadyAtMs <= nowMs)──▶ [Running + Lease{Token, ExpiresAtMs}]
     ▲                                   ▲                                             │       │            │
     │                                   │                                       Heartbeat  Complete    Lease Expires
     │                             retry + backoff                                     │       │       (ReapExpired)
     │                          (Attempts <= MaxRetries)                               │       ▼            │
     └─────── ReplayDLQ ──── [DeadLetter] ◀──────(Attempts > MaxRetries)───────────────┼───────┴────────────┘
                                                                                       ▼
                                                                                  [Succeeded] ──▶ FencedSink(token >= highest)
```

Every submitted job starts in one of two states:
- **`StateReady`:** `len(DependsOn) == 0` (no upstream blockers; eligible for `Poll` immediately).
- **`StatePending`:** has one or more upstream dependencies; transitions to `StateReady` only when **every** job in `DependsOn` reaches `StateSucceeded`.

Validation in `SubmitDAG(jobs)` must be **atomic**: if any job has a duplicate ID, references an unknown dependency (neither in the batch nor already in the scheduler), or introduces a cycle (detected via 3-color DFS: unvisited / visiting / visited), `SubmitDAG` returns an error and leaves scheduler state completely untouched.

### Why Timeouts Alone Cannot Prevent Split-Brain (Fencing Tokens)

Consider what happens when Worker 1 (`W1`) freezes right before writing to an external database:

```text
t=0    W1 calls Poll("W1", ttl=100, now=0)
         ──► Scheduler increments global token to 1, grants Lease{Job: "extract", Token: 1, ExpiresAtMs: 100}
t=150  Scheduler runs ReapExpired(150) (or reaps lazily inside Poll):
         ──► "extract" lease expired! Retries remain -> Ready; W2 polls -> gets Lease{Token: 2, ExpiresAtMs: 250}
t=160  W2 computes result and calls FencedSink.Write("out/extract", "v2", token=2)
         ──► FencedSink stores "v2", records highest["out/extract"] = 2; W2 calls Complete(..., token=2)
t=170  W1 wakes up from GC pause! It still thinks it owns the job and attempts:
         1) FencedSink.Write("out/extract", "stale-v1", token=1) ──► rejected! (1 < 2 -> ErrStaleFenceToken)
         2) Scheduler.Complete("extract", "W1", token=1, 170)    ──► rejected! (wrong state/stale token)
```

Even if `W2` has not yet called `Complete` at `t=170` (the job is still `StateRunning` under `W2`), `W1`'s late `Heartbeat` or `Complete` carries `Token: 1 != currentToken (2)` or `WorkerID != currentWorker`, so the scheduler rejects the zombie cleanly without touching `W2`'s active lease.

### Deterministic Exponential Backoff & Dead-Letter Queues (DLQ)

When an attempt fails—either via explicit `Fail(jobID, workerID, token, reason, nowMs)` or via lease expiration (`ReapExpired` / lazy reaping at the start of `Poll`)—the scheduler increments/checks `Attempts` (incremented when `Poll` issues a lease, so attempt 1 has `Attempts == 1`):
1. **Retries remaining (`Attempts <= MaxRetries`):** Note that `MaxRetries` counts *retries after the initial attempt* (so `MaxRetries = 2` allows 3 total executions: `Attempts = 1, 2, 3`). The job moves back to `StateReady` with:
   $$\text{NextReadyAtMs} = \text{failureTime} + \text{BackoffMs} \times 2^{\text{Attempts} - 1}$$
   - For explicit `Fail`, `failureTime = nowMs`.
   - For lease expiration, `failureTime = lease.ExpiresAtMs` (not `nowMs`), so lazy reaping inside `Poll(worker, ttl, nowMs)` produces the exact same `NextReadyAtMs` as eager reaping at the moment the lease expired.
2. **Retries exhausted (`Attempts > MaxRetries`):** The job transitions to `StateDeadLetter` (`DLQ()`), recording `LastError` (e.g., `reason` or `"lease expired"`). Downstream `StatePending` dependents stay blocked until an operator fixes the issue and calls `ReplayDLQ(jobID, nowMs)`, which resets `Attempts = 0`, clears `LastError`, sets `NextReadyAtMs = nowMs`, and puts the job back in `StateReady` (or `StatePending` if any upstream dependency is somehow not `StateSucceeded`).

### Trade-Offs: Lease TTL vs. Recovery Latency

| Lease TTL | Crash Recovery Time | Heartbeat Overhead | False-Expiration Risk (GC / Network Blip) |
|---|---|---|---|
| Very short (e.g. 100 ms) | Fast | High RPC rate | High (healthy slow workers get preempted) |
| Long (e.g. 5 min) | Slow (queue stalls on crash) | Minimal | Very low |
| Short TTL + `Heartbeat` | Fast on crash, safe for long tasks | Low–moderate | Low if heartbeat interval $\ll$ TTL |

### Failure Modes & Edge Cases

- **Invalid lease TTL (`leaseTTLMs <= 0`):** `Poll` must return `(Lease{}, false)` and `Heartbeat` must reject invalid TTLs cleanly instead of issuing already-expired leases.
- **Boundary condition on expiry (`ExpiresAtMs <= nowMs` vs `<`):** Treat `nowMs >= lease.ExpiresAtMs` consistently as expired across `Poll`, `ReapExpired`, `Heartbeat` (`ErrLeaseExpired`), `Complete`, and `Fail`. Also note `NextReadyAtMs <= nowMs` makes a backed-off job eligible for `Poll`.
- **Deterministic dispatch order:** `Poll` must pick the **lexicographically smallest** `JobID` among all `StateReady` jobs with `NextReadyAtMs <= nowMs`, making multi-job test schedules 100% deterministic.
- **Wrong worker vs. stale token vs. invalid state:** Validate job existence (`ErrJobNotFound`), active `StateRunning` (`ErrInvalidState`), lease expiry (`ErrLeaseExpired`), worker ownership (`ErrWrongWorker`), and token match (`ErrStaleFenceToken`) cleanly before mutating state.
- **Downstream `FencedSink` monotonicity:** `FencedSink.Write(key, value, token)` rejects writes only when `token < highest[key]` (with `ErrStaleFenceToken`), allowing idempotent retries with the *same* token (`token == highest[key]`) or newer tokens (`token > highest[key]`).
- **Thread safety:** Guard both `Scheduler` and `FencedSink` state with `sync.Mutex` so concurrent worker goroutines polling, heartbeating, and writing pass `-race`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 16-04
```

Open `work/16-04/scheduler.go` (package `scheduler`) and implement:

1. **`FencedSink`** — `Write(key, value string, token uint64) error`: rejects writes where `token < highest[key]` with `ErrStaleFenceToken`; otherwise stores `value` and updates `highest[key] = token`. (`NewFencedSink` and `Read` are provided.)
2. **`Scheduler` DAG ingestion** — `SubmitDAG(jobs []JobSpec) error`: atomically checks for empty/duplicate IDs (`ErrDuplicateJob`), unknown dependencies (`ErrUnknownDependency`), and cycles (`ErrCycleDetected`), then inserts jobs as `StateReady` or `StatePending`.
3. **`Scheduler` leasing & heartbeats**:
   - `Poll(workerID string, leaseTTLMs, nowMs int64) (Lease, bool)` — reaps expired leases first, selects the smallest ready `JobID` with `NextReadyAtMs <= nowMs`, increments the global monotonic `Token` and job `Attempts`, transitions to `StateRunning`, and returns `Lease{JobID, WorkerID, Token, Attempt, ExpiresAtMs}`.
   - `Heartbeat(jobID, workerID string, token uint64, leaseTTLMs, nowMs int64) error` — verifies active lease ownership, token, and non-expiry, then extends `ExpiresAtMs = nowMs + leaseTTLMs`.
4. **`Scheduler` completion, failure, reaping & DLQ**:
   - `Complete(jobID, workerID string, token uint64, nowMs int64) error` — verifies active lease, marks `StateSucceeded`, and promotes any downstream `StatePending` jobs whose dependencies are all `StateSucceeded` to `StateReady`.
   - `Fail(jobID, workerID string, token uint64, reason string, nowMs int64) error` — verifies active lease, records `LastError`, and schedules exponential-backoff retry or moves to `StateDeadLetter`.
   - `ReapExpired(nowMs int64) int` — reclaims all expired `StateRunning` leases using `ExpiresAtMs` as failure time and returns the count reaped.
   - `Status(jobID string) (JobSnapshot, error)`, `DLQ() []string` (sorted), and `ReplayDLQ(jobID string, nowMs int64) error` (requires `StateDeadLetter`, else `ErrNotInDLQ`).

Run the automated test suite:
```bash
./learn test 16-04
```

---

## 4. Further Reading
- Jeffrey Dean & Sanjay Ghemawat, *MapReduce: Simplified Data Processing on Large Clusters* (OSDI 2004) — [papers/mapreduce.md](../../../papers/mapreduce.md)
- Jeffrey Dean & Luiz André Barroso, *The Tail at Scale* (CACM 2013) — [papers/the-tail-at-scale.md](../../../papers/the-tail-at-scale.md)
- Martin Kleppmann, *How to do distributed locking* (2016) — why time-bounded leases require monotonic fencing tokens against GC pauses.
- Temporal & Apache Airflow architecture documentation — DAG scheduling, heartbeat timeouts, exponential backoff, and dead-letter queues.
