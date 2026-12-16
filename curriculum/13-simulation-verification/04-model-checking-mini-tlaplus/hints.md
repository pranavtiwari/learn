# Hints for 13-04: Model Checking, State-Space Exploration & Invariant Checking (Mini TLA+)

## Level 1 — BFS Queue, Visited Set, and Initial States

- Keep a slice `nodes []bfsNode` where each `bfsNode` stores `{state State, action string, parent int, depth int}`. Using indices into `nodes` makes parent-pointer trace reconstruction clean and fast.
- Before expanding transitions, seed the queue with `spec.Init`. For each initial state:
  1. Deduplicate by `s.Key()`.
  2. Enforce `maxStates > 0 && len(visited) >= maxStates` (`ViolationStateLimit`).
  3. Add to `visited`, `nodes` (`action: "INIT"`, `parent: -1`, `depth: 0`), and `queue`.
  4. Immediately run all `spec.Invariants` on `s` so depth-0 violations return a 1-step `[{Action: "INIT", State: s}]` trace.

## Level 2 — Shortest Counterexample Traces, Deadlocks, and State Limits

- Walk `idx` backward via `parent` links until `-1`, reverse the collected steps, and you obtain the exact shortest trace from `INIT` to the failing state.
- When `u` is dequeued and `transitions := spec.Next(u)` is empty (`len(transitions) == 0`):
  - Check if `(spec.Terminal != nil && spec.Terminal(u))` or `spec.AllowDeadlock`.
  - If neither holds, return `Violation: ViolationDeadlock` with `buildTrace(nodes, uIdx)`.
- When checking a transition `tr` whose `tr.Next.Key()` is not yet in `visited`:
  - Check `maxStates > 0 && len(visited) >= maxStates` first; if hit, return `ViolationStateLimit` with `StatesExplored: len(visited)`.
  - Insert into `visited`, append to `nodes`, update `maxDepth`, check invariants immediately, and enqueue.

## Level 3 — Modeling the Lock and Two-Phase Commit Protocols

- For `LockSpec(atomicAcquire bool)`:
  - State fields: `pc [2]string` (`"Idle"`, `"Try"`, `"ReadFree"`, `"CS"`) and `lock int` (`-1` when free, `0` or `1` when held).
  - Transitions per node `i`: `"Idle" -> "Try"`, then either `"Try"` with `lock==-1` -> `"ReadFree"` -> `"CS (lock=i)"` (when `atomicAcquire == false`) or directly `"Try"` with `lock==-1` -> `"CS (lock=i)"` (when `atomicAcquire == true`), and `"CS" -> "Idle (lock=-1)"`.
  - Invariant `MutualExclusion`: `!(pc[0] == "CS" && pc[1] == "CS")`.
- For `TwoPhaseCommitSpec(allowPrematureAbort bool)`:
  - State fields: `coord string` (`"Init"`, `"Preparing"`, `"Committed"`, `"Aborted"`) and `rm [2]string` (`"Working"`, `"Prepared"`, `"Committed"`, `"Aborted"`).
  - Transitions: `"Init" -> "Preparing"`; `"Working" -> "Prepared"` or `"Aborted"`; if `allowPrematureAbort`, `"Prepared"` can also transition to `"Aborted"`; Coordinator commits when both RMs are `"Prepared"` (`coord = "Committed"`), or aborts when `coord == "Preparing"` and either RM is `"Aborted"`; once `coord` is `"Committed"` or `"Aborted"`, RMs adopt the coordinator decision.
  - `Terminal(s)`: both RMs `"Committed"` or both RMs `"Aborted"`.
  - Invariant `Consistency`: never have one RM `"Committed"` and the other `"Aborted"`.
