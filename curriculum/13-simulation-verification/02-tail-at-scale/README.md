# Lesson 13-02: The Tail at Scale: Hedged Requests & Load Shedding

**Track:** `13-simulation-verification` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 75 min

**Paired Paper:** [*The Tail at Scale*](../../../papers/the-tail-at-scale.md) (Dean & Barroso, CACM 2013)

---

## 1. Why This Matters

Suppose each backend leaf server completes 99% of requests in $\le 10\text{ ms}$, while 1% hit a GC pause or compaction stall of $1{,}000\text{ ms}$. If a single user page fans out to $N = 100$ shards and blocks on the slowest response:
$$P(\text{all 100 fast}) = 0.99^{100} \approx 0.366$$
**63.4% of user requests suffer the 1-second tail!** Designing around averages (`p50`) hides catastrophic user-facing latency.

---

## 2. Core Mental Model

1. **Hedged Requests + Retry Budget:**
   - Send the primary request to replica $R_0$.
   - Only if no response arrives within `HedgeDelay` (typically the backend's `p95`), send a hedged duplicate to replica $R_1$ (up to `MaxHedges`), and use **whichever responds first**—immediately canceling losing in-flight contexts.
   - **Critical safety guardrail:** Naive hedging during a brownout multiplies traffic and causes a **retry storm**. Gate every hedge with a request-proportional `HedgeBudget` (refills e.g. `0.1` tokens per request, capped at `maxTokens`), capping extra hedge traffic to ~10% even under total outage.
2. **Load Shedding (Fail Fast Under Saturation):**
   - Unbounded queues turn temporary spikes into multi-second queuing collapse (Little's Law). A `LoadShedder` bounds `maxInFlight` and returns `ErrOverloaded` immediately when full so upstream callers can retry elsewhere or degrade gracefully.
3. **Good-Enough / Partial Results (`FanOut`):**
   - For search, feeds, or telemetry across `shards`, returning as soon as `minRequired` (e.g., 98/100) shards respond eliminates single-straggler tail latency altogether—canceling remaining slow shards immediately.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 13-02
```

Open `work/13-02/tail.go` and implement:
1. `Percentile(samples []time.Duration, p float64) time.Duration`
2. `HedgeBudget`: `NewHedgeBudget(maxTokens, refillPerRequest float64)`, `RecordRequest()`, `TryAcquire() bool`, `Tokens() float64`
3. `LoadShedder`: `NewLoadShedder(maxInFlight int)`, `Execute(ctx, fn)`, `InFlight() int`, `Rejected() int64`
4. `HedgedClient`: `NewHedgedClient(replicas int, cfg HedgedConfig)`, `Do(ctx, fn BackendFunc) (string, error)`
5. `FanOut(ctx context.Context, shards int, minRequired int, fn func(context.Context, int) (string, error)) ([]string, error)`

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
