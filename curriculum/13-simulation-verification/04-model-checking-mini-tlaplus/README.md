# 13-04: Model Checking, State-Space Exploration & Invariant Checking (Mini TLA+)

Concurrency bugs rarely fail on the common path. They hide in rare interleavings: node 0 checks a condition, pauses before acting, node 1 slips through, and both nodes enter a mutually exclusive section—or a Two-Phase Commit participant unilaterally aborts right after promising to commit.

Randomized testing tries a tiny sample of schedules. An **explicit-state model checker** (like Leslie Lamport's TLC for TLA+) systematically explores **every reachable state** via Breadth-First Search (BFS) and, when a safety invariant or deadlock breaks, prints the **shortest counterexample trace** showing how to reproduce the bug.

## Learning Objectives
- Model distributed protocols as nondeterministic state-transition systems with safety invariants.
- Deduplicate canonical state hashes during BFS state-space exploration to avoid revisiting states.
- Extract shortest counterexample action traces when an invariant or deadlock condition is violated.

## Explicit-State BFS Model Checking

```
  [INIT state(s)]
         │
         ▼
   Check Invariants ──(violated)──▶ Trace: [INIT]
         │ (ok)
         ▼
   BFS Queue + Visited Set (key = state.Key())
         │
         ├── len(Next(u)) == 0 & !AllowDeadlock & !Terminal(u) ──▶ DEADLOCK Trace
         │
         ▼
   For each Transition(Action, NextState):
     if NextState.Key() not in visited:
       visited[k] = true
       parent[NextState] = (u, Action)
       Check Invariants ──(violated)──▶ Reconstruct Shortest Counterexample Trace
       Push NextState onto BFS Queue
```

Because BFS explores states in non-decreasing order of depth (distance from `INIT`), the **first** violation discovered is guaranteed to have a minimal-length counterexample trace.

## Safety Invariants, Deadlocks, and State Explosion

1. **Safety invariant:** A predicate $P(s)$ that must hold on **every** reachable state (including initial states). Example for mutual exclusion: $\neg(\text{pc}_0 = \text{CS} \land \text{pc}_1 = \text{CS})$.
2. **Deadlock freedom:** A reachable state with zero outgoing transitions (`len(spec.Next(s)) == 0`) is a deadlock unless `spec.AllowDeadlock` is true or `spec.Terminal(s)` declares it a valid terminating state (such as `AllCommitted` or `AllAborted` in Two-Phase Commit).
3. **Canonical state keys (`Key()`):** Protocols often contain cycles (acquiring and releasing a lock repeatedly). Hashing every state into a canonical `string` key lets the visited set terminate even on infinite-horizon cyclic protocols, while `maxStates` bounds exploration when a model grows unexpectedly.

## Two Protocol Flaws You Will Expose

- **Check-then-set distributed lock (`LockSpec`):** Separating reading `lock == -1` from writing `lock = nodeID` permits both nodes to observe a free lock concurrently and enter the critical section simultaneously. Switching to an atomic CAS (`atomicAcquire = true`) eliminates the violating interleaving.
- **Premature abort in Two-Phase Commit (`TwoPhaseCommitSpec`):** Allowing a `Prepared` Resource Manager to unilaterally abort violates the `Consistency` invariant once the Coordinator commits the transaction. Disallowing premature aborts after `Prepared` makes all reachable states safe and deadlock-free.

## What You Will Build

In `checker.go` (package `modelchecker`), implement:

- **`Check(spec Spec, maxStates int) CheckResult`:** Exhaustive BFS state-space explorer with canonical deduplication, depth-0 init checking, deadlock detection (`Terminal` support), `maxStates` bounding, and parent-pointer shortest counterexample reconstruction.
- **`LockSpec(atomicAcquire bool) Spec`:** Two-node mutual exclusion model comparing non-atomic check-then-acquire against atomic CAS.
- **`TwoPhaseCommitSpec(allowPrematureAbort bool) Spec`:** Coordinator + 2 Resource Managers protocol exposing split-decision commits under premature abort vs. verified safety when prepared promises are honored.

## Verification

```bash
./learn start 13-04
./learn test 13-04
```

Further reading: [lamport-clocks.md](../../../papers/lamport-clocks.md) and [raft.md](../../../papers/raft.md).
