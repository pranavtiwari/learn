# Hints for 07-03: Declarative IaC Diff/Apply & Canary Rollouts

## Level 1 — Topological Sort & Reverse Destruction Order
Build adjacency edges `dep -> resource` for `DependsOn` and compute `inDegree` for Kahn's algorithm:
- If `len(topoOrder) < len(desired)`, return `ErrCycleDetected`.
- Use `topoOrder` for `Create` / `Update` / `Replace` steps.
- For resources present in `state` but absent from `desired`, order `Destroy` steps in **reverse** dependency order (dependents destroyed before their dependencies!).

## Level 2 — Detecting Immutable `Replace` vs. In-Place `Update`
Compare `liveAttrs` (or `stateAttrs`) against `spec.Attrs` using `maps.Equal`:
- If not in state → `ActionCreate`.
- If equal → `ActionNoop`.
- If any key in `spec.ImmutableKeys` changed (`oldVal != newVal` or added/removed) → `ActionReplace`.
- Otherwise → `ActionUpdate`.

## Level 3 — Concurrency-Safe State Locking
In `Engine`, use an `atomic.Bool` (`locked`) with `CompareAndSwap(false, true)`:
```go
if !e.locked.CompareAndSwap(false, true) {
    return nil, ErrStateLocked
}
defer e.locked.Store(false)
```
Note: do NOT hold `e.mu` across `provider` calls if a test tests concurrent `Apply()` triggering `ErrStateLocked` while the first `Apply()` is mid-flight inside a slow `provider.Create`! Using `atomic.Bool` for the state lock + a short mutex for `e.state` map updates ensures a concurrent caller gets `ErrStateLocked` immediately!
