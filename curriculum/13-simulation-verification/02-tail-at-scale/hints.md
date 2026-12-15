# Hints for 13-02: The Tail at Scale

## Level 1 — `Percentile` and `LoadShedder`
For `Percentile(samples, p)`:
- Return `0` if `len(samples) == 0`.
- Copy `samples` before sorting so you never mutate the caller's slice!
- Compute `idx := int(math.Ceil(p/100.0*float64(len(sorted)))) - 1`, then clamp to `[0, len(sorted)-1]`.

For `LoadShedder`:
- Use a buffered channel `sem: make(chan struct{}, maxInFlight)` (or an atomic counter).
- Non-blocking acquire: `select { case ls.sem <- struct{}{}: ... default: ls.rejected.Add(1); return "", ErrOverloaded }`.
- Release in `defer func() { <-ls.sem }()` so panics/errors never leak slots.

## Level 2 — `HedgedClient.Do` Without Goroutine Leaks
Inside `Do(ctx, fn)`:
1. Create a cancellable child context `runCtx, cancel := context.WithCancel(ctx)` and `defer cancel()`.
2. Create a buffered result channel `resCh := make(chan attemptResult, maxAttempts)` sized to the maximum possible attempts (`1 + min(MaxHedges, replicas-1)`), so slow losers can always send their result and exit cleanly even after `Do` has returned!
3. Start primary attempt (`attempt 0`).
4. Loop while `inFlight > 0` or `nextHedge <= maxHedges`:
   - Wait on `resCh`, `ctx.Done()`, or a `time.NewTimer(cfg.HedgeDelay)` (remember to stop the timer cleanly!).
   - On first `res.err == nil`, return `res.val, nil` (`defer cancel()` immediately aborts losing replicas).
   - On `res.err != nil`, if more hedges remain and `budget.TryAcquire()` succeeds, launch the next hedge **immediately** instead of waiting for `HedgeDelay`.

## Level 3 — `FanOut` Fast Success and Fast Failure
In `FanOut(ctx, shards, minRequired, fn)`:
- Validate `minRequired <= 0` (return empty slice) and `minRequired > shards` (return `ErrInsufficientReplicas`).
- Use `runCtx, cancel := context.WithCancel(ctx)` and `defer cancel()`.
- Launch all `shards` goroutines writing `{val, err}` to a buffered channel `ch` of size `shards`.
- Track `successes := 0` and `failures := 0`:
  - As soon as `len(results) >= minRequired`, return `results, nil` (`defer cancel()` cancels stragglers!).
  - As soon as `shards - failures < minRequired`, it is mathematically impossible to succeed—return `nil, ErrInsufficientReplicas` immediately!
