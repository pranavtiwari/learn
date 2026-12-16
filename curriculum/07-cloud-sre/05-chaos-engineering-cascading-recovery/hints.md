# Hints for 07-05: Chaos Engineering & Cascading Failure Recovery

## Level 1 — Mental Model: state beyond the fault window

The fault ends, but the *state* it created does not. Track a retry `backlog` across ticks: `offered = BaseLoad + backlog`. The whole lesson hinges on failures feeding tomorrow's offered load. Draw one tick on paper: offered → (bulkhead/shed) → attempted → succeeded/failed → next backlog. If your simulation has no cross-tick state, it cannot be metastable and the tests comparing defended vs undefended recovery will fail.

### Sub-check

Ask: "after the fault window closes, what is still different about tick *t*+1?" The answer must be the backlog (and nothing else — no hidden global 'crashed' flag).

## Level 2 — Algorithm: capacity, thrash, and breaking the loop

Effective capacity blends healthy and faulted fleet fractions: `effCap = capacity * ((1-Fraction) + Fraction*factor)` with factors blackout 0, loss `1-LossRate`, latency `100/(100+LatencyMs)`, gray 0.5. Overload thrashes quadratically: successes `= effCap²/attempted`. Next backlog is `failed * MaxRetries/(MaxRetries+1)`, capped by the retry budget (`RetryBudgetPercent`% of `BaseLoad`); shed requests are dropped and *never* enter the backlog. Blast radius is a reverse-graph reachability: target plus everything that transitively depends on it, sorted.

### Invariants to preserve every tick

`Attempted + Shed == Offered`, `Succeeded + Failed == Attempted`, `Retried` is the backlog presented this tick, and `SuccessRate = Succeeded/Offered`.

## Level 3 — Concrete pitfalls: gray failures and AIMD bounds

Gray faults are not just less capacity: after computing nominal successes, **30% of them silently fail** (counted in `Failed`, eligible for retry — that churn is the point), and p95 inflates. For the adaptive limiter, success adds `1/limit` (so growth slows as the limit grows) and failure halves, always clamping to `[min, max]`; reject non-positive/NaN RTTs in `OnSuccess` without changing the limit. In `PlanExperiment`, validate config fields *before* computing blast radius so every invalid case errors instead of panicking — and detection of cycles needs a DFS coloring pass (`Validate`), not just unknown-dependency checks.
