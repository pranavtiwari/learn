# Lesson 06-01: Failure Modes, Retries, Circuit Breakers & Idempotency

**Track:** `06-distributed-systems` | **Difficulty:** L2 (Builder) | **Language:** Go | **Est. Time:** 75 min

---

## 1. Why This Matters

In-process calls either work or panic. Distributed calls live in between: a timeout tells you almost nothing — the server may have crashed before reading your request, or may have committed the write and crashed before replying. That ambiguity is a **partial failure**, and it is the normal case over a network, not the exception (you met the raw version of it in 04-01: bytes get split, delayed, and lost).

Three naive reactions make partial failures *worse*:

- **Retry immediately, forever.** When a dependency is already drowning, every client retrying at full rate adds load to a service with no spare capacity — a **retry storm**. The cure that killed the patient.
- **Retry everything.** A validation error will fail identically on attempt 2 and attempt 200. Retrying *permanent* errors wastes budget and delays the real error.
- **Retry non-idempotent work.** If a timed-out "charge card" RPC actually succeeded server-side, retrying charges twice. Retries are only safe when the operation is idempotent or deduplicated.

This lesson builds the four standard defenses, and composes them into one client policy: **full-jitter backoff** (spread retries out), **retry budgets** (cap total retry load), **circuit breakers** (fail fast while a dependency is down), and **idempotency keys** (make duplicate delivery harmless).

---

## 2. Core Mental Model

### Full-jitter exponential backoff

```text
cap(attempt) = min(Max, Base * Factor^attempt)     attempt is 0-based
delay        = Uniform[0, cap]                     <- "full jitter"
```

Two ideas compound. *Exponential* growth gives a struggling server room to recover. *Full jitter* — sleeping a uniform random amount anywhere in `[0, cap]` instead of exactly `cap` — spreads a thousand clients' retries across the whole window instead of synchronized spikes at the same instant (the thundering herd). Expected wait is `cap/2`, but the spread is the point. Defaults here: `Base <= 0` → 100ms, `Max <= 0` → 30s, `Factor <= 1` → 2, negative attempt → 0. The delay must **never exceed the cap** — that bound is the testable contract, regardless of the RNG draw.

### Retry budgets: bound the *rate* of retries

Backoff slows each client down but bounds nothing in aggregate. A **retry budget** caps retries per sliding window (e.g. "at most 20% of requests may be retries", or simply "≤ N retries/min"): the client records a timestamp per retry, purges stamps older than the window, and stops retrying (returning the last error) once the count hits the cap. Crucially, the **first attempt is free** — the budget is consulted only before a *retry*, never before the initial try.

### Circuit breaker: sliding-window state machine

```text
                 failures >= threshold
                 within Window
        +------------------------------------------+
        |                                          v
     +--------+    cooldown       +----------+  +--------+
     | CLOSED | ----------------> |   OPEN   |  | HALF-  |
     +--------+  (fail fast now)  +----------+  | OPEN   |
        ^                            ^          +--------+
        |                            |               |
        |      probe failure         +---------------+
        |      (reopen, fresh cooldown)
        +-------------------------------------------+
              probe success (failures cleared)
```

- **Closed:** calls pass through. Failures are timestamped in a sliding `Window`; reaching `FailureThreshold` of them opens the breaker. A *success* in Closed does **not** erase failures — only the window sliding does. (Success-counting breakers exist, but that is not this spec.)
- **Open:** `Allow()` returns false for the whole `Cooldown`; the client fails fast instead of piling onto a dead dependency.
- **HalfOpen:** after the cooldown (evaluated lazily on `State()`/`Allow()`), a limited number of probes (`HalfOpenProbes`, default 1) are admitted; extra calls are rejected while a probe is in flight. One probe **success closes** the breaker and clears failures; one probe **failure reopens** it with a fresh cooldown.

All methods are mutex-guarded; tests inject a fake clock via the exported `NowFunc` field so no test ever sleeps for a real cooldown.

### Idempotency keys: at-most-once side effects

The client generates a unique key per logical operation and sends it with every retry. The server keeps a store from key → result:

1. First caller for a key registers an entry (with a `done` channel) **before** running the work, then runs it **without holding the store mutex** — duplicates and other keys never block on the lock.
2. Concurrent duplicates find the entry and wait on `done`; later duplicates find the finished entry. Both return the **same value and error** (`replayed=true`) — successes *and* errors are cached, so `fn` runs **exactly once per key, ever**.
3. The empty key is the exception: no dedup requested, `fn` runs directly every time, nothing cached.

Caveat for production: this in-memory store forgets everything on restart and grows unboundedly — a real system persists key → result atomically with the underlying write (same transaction/row), and evicts after a TTL that outlives every client's retry horizon. The concurrency contract here — register-then-run-unlocked, waiters replay — is exactly the part you must get right regardless of storage.

### Errors: permanent vs temporary

`Permanent(err)` wraps an error retrying cannot fix. `CallWithPolicy` returns it after **one** attempt (it still records one breaker failure — a surge of permanent errors is signal too), while temporary errors are retried subject to attempts, budget, and backoff.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 06-01
```

Open `work/06-01/resilience.go` and implement (package `resilience`, stdlib only):

1. **Errors:** `PermanentError{Err}` with `Error()`/`Unwrap()`; `Permanent(err)` (nil → nil, no double-wrap); `IsPermanent(err)` via `errors.As`; sentinel `ErrCircuitOpen`.
2. **`Backoff.Delay(attempt, rnd)`** — full jitter in `[0, min(Max, Base*Factor^attempt)]` with the defaults above; nil `rnd` returns `cap/2` rather than panicking.
3. **`RetryBudget`** — `NewRetryBudget(maxRetries, window)` and `Allow(now)`: purge stamps `<= now-window`, allow+record while count `< maxRetries`. Defaults: negative retries → 0, non-positive window → 1m.
4. **`CircuitBreaker`** — `NewCircuitBreaker(threshold, window, cooldown)` (defaults 5 / 1m / 30s, `HalfOpenProbes`=1), `State()` (lazy Open→HalfOpen), `Allow()` (closed admits; half-open admits ≤ probes in flight), `OnSuccess()` (half-open success closes + clears; closed keeps sliding failures), `OnFailure()` (prune window, append, open at threshold; half-open failure reopens). Inject clocks through `NowFunc`.
5. **`IdempotencyStore.Execute(key, fn)`** — register-before-run, run unlocked, waiters replay value+error with `replayed=true`, errors cached, empty key bypasses; plus `Len()`.
6. **`CallWithPolicy(ctx, op, Policy)`** — `MaxAttempts` is the **total** attempts including the first (≤0 → 3). Breaker admission once per call (`ErrCircuitOpen` if refused); permanent → return now; temporary → retry while budget allows, sleeping `Backoff.Delay(attempt-1, p.Rand)` via `p.Sleep` if set else a context-aware real sleep. Exactly one `OnSuccess`/`OnFailure` per call; cancelled `ctx` → `ctx.Err()`.

Run the automated test suite:

```bash
./learn test 06-01
```

Tests use seeded RNGs (`rand.NewSource(1)`), an injected fake clock, and a recording fake sleeper — no real waiting, fully deterministic. They cover jitter bounds over thousands of samples, budget/window expiry at exact times, every breaker transition, 20-goroutine duplicate delivery running `fn` once, and each composition rule of `CallWithPolicy`.

---

## 4. Further Reading

- Michael Nygard, *Release It!* (2nd ed.) — the original treatment of circuit breakers, bulkheads, and fail-fast in production.
- Google, *Site Reliability Engineering* — chapters on handling overload, retries, and client-side throttling budgets.
- Marc Brooker, "Exponential Backoff And Jitter", AWS Architecture Blog — the full-jitter formula used here.
- Kleppmann, *Designing Data-Intensive Applications*, Ch. 8 ("The Trouble with Distributed Systems") — partial failures and timeouts as the defining distributed-systems problem.
