# Hints for 06-02: Logical Clocks, Causality & Vector Clocks

## Level 1 — Missing Keys and Defensive Copies
In `VectorClock.Compare`, iterate over the **union** of keys in both `vc.entries` and `other.entries` (treat absent keys as `0`). That way `{ "a": 1, "b": 0 }` and `{ "a": 1 }` compare as `Equal`, not `Concurrent` or `After`.

Always return deep copies in `Copy()`, `CausalStore.Put`, and `CausalStore.Get` so callers mutating a returned `VectorClock` cannot corrupt stored history.

## Level 2 — Implementing `Compare`
Track two booleans while scanning all keys in `vc` and `other`:
```go
hasLess := false
hasGreater := false
```
If `a < b`, set `hasLess = true`; if `a > b`, set `hasGreater = true`. After scanning both maps:
- `!hasLess && !hasGreater` -> `Equal`
- `hasLess && !hasGreater` -> `Before`
- `!hasLess && hasGreater` -> `After`
- `hasLess && hasGreater` -> `Concurrent`

## Level 3 — Sibling Pruning in `CausalStore`
For `Put(key, value, nodeID, context)`:
1. Create `newClock`: if `context == nil`, `NewVectorClock()`, else `context.Copy()`. Call `newClock.Increment(nodeID)`.
2. Filter existing versions for `key`: keep only versions `v` where `v.Clock.Compare(newClock)` is neither `Before` nor `Equal` (i.e., keep `Concurrent` or `After` siblings).
3. Append `VersionedValue{Value: value, Clock: newClock.Copy()}` and return `newClock.Copy()`.

For `MergeReplica(key, remote)`:
Combine local versions and deep-copied remote versions, then keep only maximal elements: drop any candidate `i` if some other candidate `j` has `cand[i].Clock.Compare(cand[j].Clock) == Before`, and skip exact clock duplicates (`Equal`) you already kept.
