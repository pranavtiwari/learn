# Lesson 07-05: Chaos Engineering & Cascading Failure Recovery

**Track:** `07-cloud-sre` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 90 min

> Reference: Pair with [Observability Stack Guide](../../../guides/observability-stack.md) (07-04 metrics/traces are how you *detect* these failures).

---

## 1. Why This Matters

The dangerous outages are not the faults themselves — they are the **feedback loops** the faults trigger. A 10-tick dependency blackout ends, yet the service stays down for hours: every failed request retried, retries themselves timed out, and the retry backlog alone exceeds capacity. This is a **metastable failure**: a stable bad equilibrium that persists after the trigger is gone. Gray failures (slow/wrong-but-200 responses) make it worse because health checks pass while clients churn.

Chaos engineering with **blast-radius bounds** and a **steady-state hypothesis** lets you provoke these loops in a *simulated, deterministic* topology — no real fault injection — and tune the defenses that break them: retry budgets, bulkheads, and load shedding.

---

## 2. Core Mental Model

### 2.1 Topology & blast radius

```text
web --> api --> db        batch (isolated)
BlastRadius(db) = {api, db, web}   (target + transitive dependents)
BlastRadius(batch) = {batch}
```

`Topology.Validate` rejects empty/duplicate names, non-positive capacity/instances, self-dependencies, unknown dependencies, and cycles. A plan is refused when the blast-radius fraction exceeds `MaxAffectedPercent`.

### 2.2 The tick simulation & metastability

```text
offered  = BaseLoad + retryBacklog
attempted = min(offered, bulkhead, shedLimit)     shed = offered - attempted (fail fast)
success  = attempted                       if attempted <= effCap
         = effCap^2 / attempted            if attempted > effCap   (overload thrash)
backlog' = min(failed * MaxRetries/(MaxRetries+1), retryBudgetCap)
```

During the fault window only the target's *effective* capacity degrades: the healthy fleet fraction `(1-Fraction)` stays at full capacity, the faulted `Fraction` degrades by fault kind — blackout `0`, loss `1-LossRate`, latency `100/(100+LatencyMs)`, gray `0.5` with 30% of nominal successes silently failing. Because failed attempts re-enter as backlog, an undefended system whose backlog alone exceeds capacity keeps thrashing **after** the fault ends (metastable). Shed requests are dropped, never retried — that is what breaks the loop, together with retry budgets.

### 2.3 Defenses & steady state

- **Retry budget:** caps retried requests per tick at `RetryBudgetPercent`% of `BaseLoad` (`0` = unlimited; `MaxRetries=0` = no retries).
- **Bulkhead:** `BulkheadLimit` caps attempted requests per tick (`0` = unlimited), isolating the faulted dependency.
- **Load shedding:** `LoadShedThreshold > 0` sheds everything above `threshold * effCap` (`0` = disabled).
- **Adaptive limiter (AIMD):** `OnSuccess` adds `1/limit`, `OnFailure` halves — bounded by `[min, max]`.
- **Steady-state hypothesis:** `VerifySteadyState` requires *every* tick to meet `MinSuccessRate` and `MaxP95Ms`; `FirstRecoveryTick` finds the first tick back above a threshold after a dip.

Edge cases: unknown target/fault, `Fraction` outside `(0,1]`, non-positive duration, loss fault without `LossRate in (0,1)`, latency fault without `LatencyMs > 0`, invalid defense values, and `FaultStart` outside `[0,Ticks)` all error. The simulation is fully deterministic — identical inputs give identical `TickStats`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 07-05
```

Open `work/07-05/chaos.go` and implement (package `chaos`):

1. **Topology:** `Service{Name string; Capacity, Instances int; Dependencies []string}`, `Topology{Services []Service}`, `Validate() error`, and `BlastRadius(t Topology, target string) ([]string, float64, error)` — sorted target + transitive dependents and their fraction.
2. **Planning:** `FaultKind` (`FaultLatency|FaultLoss|FaultBlackout|FaultGray`, with `String()`), `ExperimentConfig`/`ExperimentPlan` (`Target, Affected, AffectedFraction, Fraction, DurationTicks, Fault, LatencyMs, LossRate, MaxAffectedPercent`), `PlanExperiment(t, cfg) (ExperimentPlan, error)` — validate everything above plus the blast-radius bound.
3. **Simulation:** `DefenseConfig{MaxRetries int; RetryBudgetPercent float64; BulkheadLimit int; LoadShedThreshold float64}`, `SimConfig{BaseLoad, Ticks, FaultStart int; Defense DefenseConfig}`, `TickStats{Tick, Offered, Attempted, Succeeded, Failed, Shed, Retried int; SuccessRate, P95Ms float64}`, `Simulate(t, plan, cfg) ([]TickStats, error)` per §2.2.
4. **Verification:** `SteadyState{MinSuccessRate, MaxP95Ms float64}`, `VerifySteadyState(stats, ss) bool`, `FirstRecoveryTick(stats, minSuccessRate) int` (returns first tick ≥ threshold after a dip; `stats[0].Tick` if never dipped; `-1` if never recovers/none).
5. **Adaptive limiter:** `NewAdaptiveLimiter(initial, minLimit, maxLimit float64) (*AdaptiveLimiter, error)`, `Allow() bool`, `OnSuccess(rttMs float64)`, `OnFailure()`, `Limit() float64`.

Run the automated test suite:

```bash
./learn test 07-05
```

---

## 4. Further Reading

- Nathan Bronson et al., *"Metastable Failures in Distributed Systems"* (HotOS '21) — the trigger/backlog persistence model simulated here.
- Casey Rosenthal & Nora Jones (eds.), *Chaos Engineering* (O'Reilly) — steady-state hypotheses and blast-radius control.
- Netflix concurrency-limits / adaptive limiting literature — AIMD limiters as in §2.3.
- Beyer et al., *The Site Reliability Workbook* — error budgets and recovery objectives.
