# 16-04: Distributed Job Scheduler & Workflow Orchestrator (Leases, DAGs & Dead-Letter Queues)

Workflow engines like Temporal, Airflow, and AWS Step Functions orchestrate multi-step jobs where downstream tasks must wait for upstream dependencies, crashed workers must yield their work automatically, and permanently broken payloads must be quarantined rather than wedging the queue.

Building a reliable orchestrator requires solving two classic distributed-systems hazards at once: **dependency ordering** (DAG topological execution) and **split-brain zombie workers** (protecting external side effects with **leases** and **monotonic fencing tokens**).

## Learning Objectives
- Schedule ready DAG tasks dynamically as upstream dependencies succeed.
- Protect against zombie workers using time-bounded leases, heartbeats, and monotonic fencing tokens.
- Route permanently failing jobs to dead-letter queues with backoff and replay support.

## Architecture Overview

```
                 SubmitDAG (cycle check + dep graph)
                                │
                                ▼
  [Pending] ──(deps done)──▶ [Ready] ──(Poll)──▶ [Running + Lease(token=T, exp)]
     ▲                          ▲                    │       │         │
     │                          │                    │       │         ▼
     │                    retry + backoff      Heartbeat  Complete   Lease Expires
     │                          │                            │       (ReapExpired)
     └─────── ReplayDLQ ──── [DeadLetter] ◀──(retries used)──┼───────┘
                                                             ▼
                                                        [Succeeded] ──▶ FencedSink(token >= highest)
```

## Why Timeouts Alone Cannot Prevent Split-Brain

Suppose Worker 1 holds a 100ms lease on job `extract` and pauses for 200ms due to a GC pause or network hiccup:

```
t=0    W1 polls job "extract" ──▶ gets Lease{Token: 1, ExpiresAtMs: 100}
t=150  Scheduler reaps expired lease, grants W2 Lease{Token: 2, ExpiresAtMs: 250}
t=160  W2 writes output to FencedSink with token=2 (accepted; highest[key]=2) and completes
t=170  W1 wakes up! It still thinks it holds the lock and tries FencedSink.Write(..., token=1)
       ──▶ FencedSink checks 1 < 2 and rejects W1 with ErrStaleFenceToken!
```

Even if Worker 1 sends a late `Complete` or `Heartbeat` back to the scheduler, the scheduler checks the fencing token (`token != currentToken`) and rejects the zombie cleanly.

## Retry Backoff & Dead-Letter Queues (DLQ)

1. **Exponential backoff:** When attempt $k \ge 1$ fails (via explicit `Fail` or lease expiration) and `Attempts <= MaxRetries`, the job moves back to `StateReady` with `NextReadyAtMs = failureTime + BackoffMs * 2^(Attempts-1)`. For explicit `Fail`, `failureTime = nowMs`; for lease expiration, backoff is computed from `lease.ExpiresAtMs + backoff` so lazy reaping inside `Poll` produces the exact same `NextReadyAtMs` as eager reaping at expiry.
2. **Dead-letter quarantine:** Once `Attempts > MaxRetries`, the job transitions to `StateDeadLetter` (`DLQ()`). Downstream dependents remain safely `StatePending` until an operator inspects the failure and triggers `ReplayDLQ(jobID, nowMs)`.

## What You Will Build

In `scheduler.go` (package `scheduler`), implement:

- **Atomic DAG ingestion (`SubmitDAG`):** Duplicate detection, unknown dependency validation, 3-color cycle detection (`ErrCycleDetected`), and initial `StateReady` vs `StatePending` placement.
- **Deterministic leasing (`Poll`, `Heartbeat`, `ReapExpired`):** Lexicographically ordered ready-queue dispatch honoring `NextReadyAtMs <= nowMs`, rejecting `leaseTTLMs <= 0`, monotonic fencing tokens, lease extension, and expiration reaping.
- **Completion, failure & DLQ (`Complete`, `Fail`, `DLQ`, `ReplayDLQ`, `Status`):** Downstream dependency unlocking, exponential backoff retries, DLQ quarantine, and replay.
- **Downstream storage guard (`FencedSink`):** Enforces `token >= highestSeen[key]` to block stale zombie writes end to end.

## Verification

```bash
./learn start 16-04
./learn test 16-04
```

Further reading: [mapreduce.md](../../../papers/mapreduce.md) and [the-tail-at-scale.md](../../../papers/the-tail-at-scale.md).
