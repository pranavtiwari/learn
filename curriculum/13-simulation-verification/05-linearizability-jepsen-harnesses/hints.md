# Hints for 13-05: Linearizability Checking & Jepsen-Style Fault Harnesses

## Level 1 — Precedence and the Sequential Model

- Op `j` precedes op `i` iff `ops[j].End <= ops[i].Start`. Precompute `preds[i]` once — do not recompute inside the recursion.
- The model is just `map[string]int` with missing key = `0`. A read is legal only when `model[op.Key] == op.Value`; a write sets `model[op.Key] = op.Value`.
- `ValidateHistory` first: duplicate `ID`, `Start >= End`, or a kind other than `OpRead`/`OpWrite` is an error. `CheckLinearizable` on invalid input returns `(false, nil)` — it must not search.

## Level 2 — Wing–Gong Search and Memoization

- State = `done []bool` plus the model map plus the current `path []Op`. An op is *available* iff not done and every predecessor is done.
- Iterate candidates in deterministic order (sort indices by `End`, then `ID` once, up front). Prune disagreeing reads without recursing; apply writes, recurse, then undo (restore the old value, or delete the key if it was absent).
- Memo key: done-bitset string + model encoded over the *sorted set of all keys appearing in the ops*, using the default `0` for absent keys — this canonicalizes "absent" vs "explicitly 0". Cache only failed states.
- Support arbitrary `n`: use `[]bool` + string memo keys, not a fixed-width bitmask.

## Level 3 — Witness Checking and the Recorder

- `LinearizationValid` should share no search code with the checker: check permutation-by-ID (full struct equality), check every precedence pair's positions, then simulate the model straightforwardly over `order`.
- Recorder: allocate `ID`/`Start` under `Recorder.mu`, invoke the register **outside** that lock, then allocate `End` under the lock again. The monotonic clock guarantees `Start < End` and concurrent goroutines get overlapping intervals naturally.
- `History()` must return a copy sorted by `ID` — completion order is not ID order.
- Pitfall: keys in the memo must be canonical. If you encode only keys present in the map, `{x:0}` written explicitly and a never-written `x` produce different keys for semantically identical states — correct but slower; encode over all history keys with default `0` instead.
