# Lesson 13-02: The Tail at Scale: Hedged Requests & Load Shedding

**Track:** `13-simulation-verification` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 75 min

**Paired Paper:** [*The Tail at Scale*](../../../papers/the-tail-at-scale.md) (Dean & Barroso, CACM 2013)

---

## 1. Why This Matters

Averages lie in distributed systems. Suppose each stateless leaf server finishes 99% of RPCs in $\le 10\text{ ms}$, while just 1% suffer a stop-the-world GC pause, LSM compaction stall, or noisy-neighbor CPU throttle taking $1{,}000\text{ ms}$. If an API gateway fans out a single user request to $N = 100$ backend shards and blocks until all 100 respond:

$$P(\text{all 100 fast}) = 0.99^{100} \approx 0.366 \implies P(\text{tail} \ge 1{,}000\text{ ms}) \approx 63.4\%$$

More than half of all end-user requests hit the 1-second tail, even though every individual backend claims "our p99 is 10 ms and our average is 4 ms." Worse, naive mitigations create catastrophic second-order failures: firing unthrottled duplicate retries whenever latency spikes doubles or triples backend load during a brownout, pushing saturated queues past the tipping point into a **retry storm** where zero useful work completes.

Understanding Dean & Barroso's tail-tolerance toolkit — **hedged requests gated by a request-proportional token bucket**, **fail-fast concurrency load shedding**, and **partial/good-enough fan-out** — lets you bound p99 latency mathematically without turning transient slowdowns into total outages.

---

## 2. Core Mental Model

### Measuring the Tail (`Percentile`)

Before mitigating tail latency, you must measure it accurately without corrupting caller buffers. Given an unsorted `[]time.Duration` slice of length $N$, **nearest-rank percentile** ($0 \le p \le 100$) sorts a *copy* of the slice ascending and picks index $\lceil \frac{p}{100} N \rceil - 1$ (clamped to `[0, N-1]`, returning `0` on empty input). Why nearest-rank rather than linear interpolation? Nearest-rank always returns an actual observed sample latency and aligns directly with `HedgeDelay` calibration: setting `HedgeDelay = p95` means only the slowest 5% of primaries ever trigger a backup attempt.

### Hedged Requests & Retry-Storm Budgets (`HedgedClient` + `HedgeBudget`)

A hedged request keeps single-request overhead tiny while slashing tail latency by racing a backup replica only when the primary stalls:

```text
t = 0ms           Send primary to R0 ─────────────────────────────► (if fast < HedgeDelay: return R0, done!)
                     │
t = HedgeDelay       ├── No response yet & HedgeBudget.TryAcquire() OK:
(or primary err!)    │   Send hedge to R1 ──► fast response wins ──► cancel R0 context immediately!
                     │
t = next HedgeDelay  └── Repeat up to MaxHedges distinct replicas; wait for first nil error (or last error)
```

Three invariants make `HedgedClient` production-safe:
1. **Immediate failover on error:** If the primary returns an error *before* `HedgeDelay` expires (e.g., connection refused), do not sleep waiting for the timer — launch the next distinct replica immediately.
2. **Cancel losers via `context.WithCancel`:** The instant any replica succeeds, cancel the child contexts of all slower in-flight attempts so backends stop wasting CPU/disk I/O on abandoned work.
3. **Request-proportional `HedgeBudget`:** A thread-safe token bucket starts at `maxTokens`, adds `refillPerRequest` (e.g., `0.1`) on every incoming `Do()`, and consumes `1.0` token per hedge via `TryAcquire()`. Even if every backend slows down simultaneously, hedging is hard-capped at `10%` extra traffic, making retry storms mathematically impossible.

### Fail-Fast Concurrency Control (`LoadShedder`)

By Little's Law ($L = \lambda W$), letting requests pile up in unbounded goroutine queues when service latency rises explodes queuing wait $W$ until every request times out *after* consuming backend work. A `LoadShedder` caps active executions at `maxInFlight` using a buffered channel semaphore (`make(chan struct{}, maxInFlight)`):

```text
Execute(ctx, fn)
  ├── select { case sem <- struct{}{}:  run fn(ctx), defer <-sem
  └──          default:                 rejected.Add(1); return "", ErrOverloaded }
```

Rejecting excess load in microseconds protects tail latency for admitted requests and lets callers degrade gracefully or route elsewhere.

### Good-Enough Partial Results (`FanOut`)

When querying `shards` independent partitions (search indices, recommendation candidates, metrics aggregators), returning as soon as `minRequired` shards succeed (e.g., 98 of 100) eliminates straggler tail latency completely:

- Launch goroutines for `0..shards-1` under a shared cancelable `ctx`.
- On each result: if `err == nil`, append to `results`; once `len(results) == minRequired`, cancel `ctx` to abort slower stragglers and return `results, nil`.
- **Fail fast on impossibility:** Track `failures`; the instant `shards - failures < minRequired`, reaching `minRequired` is mathematically impossible — cancel remaining shards and return `nil, ErrInsufficientReplicas` immediately instead of waiting for slow shards to time out.

### Failure Modes & Edge Cases

- **IEEE-754 float64 accumulation in `HedgeBudget`:** Adding `0.1` ten times yields `0.9999999999999999 < 1.0` in IEEE-754! `TryAcquire()` must allow a tiny epsilon (e.g. `tokens + 1e-9 >= 1.0`, clamping `tokens` to `>= 0` after subtracting `1.0`) so `10` requests with `0.1` refill actually grant `1` hedge token. Negative `maxTokens`/`refillPerRequest` clamp to `0`.
- **Pre-canceled or timed-out contexts:** Both `HedgedClient.Do` and `FanOut` must check `ctx.Err()` upfront before launching backend calls (returning `ctx.Err()` without invoking `fn`), and propagate `ctx.Done()` mid-flight (`context.DeadlineExceeded` / `context.Canceled`).
- **Duplicate replica selection:** `HedgedClient` must pick distinct replicas per attempt (e.g., round-robin starting offset via `next.Add(1)`) and cap total attempts at `min(1 + MaxHedges, replicas)` when `replicas >= 1`.
- **Slice mutation in `Percentile`:** Never sort `samples` in place — copy first so callers' telemetry arrays remain untouched.
- **Boundary cases in `FanOut`:** `minRequired <= 0` returns `([]string{}, nil)` immediately (unless `ctx` is already canceled); `shards <= 0` or `minRequired > shards` returns `ErrInsufficientReplicas` immediately.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 13-02
```

Open `work/13-02/tail.go` and implement, in pure stdlib Go:

1. **`Percentile(samples []time.Duration, p float64) time.Duration`** — non-mutating nearest-rank percentile (`0` on empty slice; clamped `p <= 0` / `p >= 100`).
2. **`HedgeBudget`** — thread-safe `RecordRequest()` (adds `refillPerRequest`, capped at `maxTokens`) and `TryAcquire() bool` (IEEE-754-safe `1.0` token acquisition).
3. **`LoadShedder`** — non-blocking `Execute(ctx, fn)` using `ls.sem` (`ErrOverloaded` + `ls.rejected.Add(1)` when full; check `ctx.Err()` before or during execution as appropriate).
4. **`HedgedClient.Do(ctx, fn BackendFunc) (string, error)`** — primary + up to `MaxHedges` distinct replicas triggered on `HedgeDelay` or early error, gated by `cfg.Budget` when non-nil, canceling losing replicas as soon as one succeeds, and returning the last error if all fail.
5. **`FanOut(ctx, shards, minRequired, fn) ([]string, error)`** — concurrent scatter-gather returning as soon as `minRequired` shards succeed (canceling stragglers) or failing fast with `ErrInsufficientReplicas` once impossible.

Run the automated test suite and benchmark:
```bash
./learn test 13-02
./learn bench 13-02
```

---

## 4. Further Reading
- [Paper Distillation: The Tail at Scale](../../../papers/the-tail-at-scale.md)
- [Jeff Dean's Latency Numbers](../../../guides/latency-numbers.md)
- Production Incident Lab: `./learn incident start inc-01` (Retry Storm)
- Marc Brooker, *Timeouts, retries, and backoff with jitter* (AWS Builders' Library) — production retry-budget and backoff patterns.
