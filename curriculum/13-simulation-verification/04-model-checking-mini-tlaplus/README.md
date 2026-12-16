# 13-04: Model Checking, State-Space Exploration & Invariant Checking (Mini TLA+)

**Track:** `13-simulation-verification` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

Distributed concurrency bugs almost never trigger on the happy path. They hide in rare two-thread or multi-node interleavings: Node 0 reads `lock == -1`, gets preempted by a GC pause or OS scheduling slice, Node 1 also reads `lock == -1`, and both enter the critical section simultaneously; or in Two-Phase Commit, a participant `Prepared` to commit unilaterally aborts right as the Coordinator commits on the other shard.

Conventional unit tests test the schedule you scripted. Randomized stress tests sample a tiny fraction of possible schedules and — when they do catch a 1-in-10,000 interleaving — often cannot explain *how* the system got there. An **explicit-state model checker**, pioneered by tools like Leslie Lamport's **TLC** for TLA+, flips the approach: model the protocol as a nondeterministic state-transition graph, explore **every reachable state** via Breadth-First Search (BFS), check safety invariants at every step, and emit the **shortest possible counterexample trace** from `INIT` to the bug.

Building a mini explicit-state model checker and encoding two classic protocol specifications (`LockSpec` and `TwoPhaseCommitSpec`) reveals why formal verification catches subtle races long before production deployment — and where state explosion sets its practical limits.

---

## 2. Core Mental Model

### Explicit-State BFS Model Checking (`Check`)

Every model is defined by a `Spec`: a slice of initial states `Init`, a nondeterministic transition function `Next(State) []Transition`, a list of safety `Invariants`, and deadlock semantics (`AllowDeadlock`, `Terminal`).

```text
  spec.Init ──► enqueue at depth 0 (Action: "INIT", parent: -1), dedup by State.Key()
                     │
                     ▼
             pop u from BFS queue
                     │
         ┌───────────┴───────────┐
         │ invariant P(u) false? │── yes ──► ViolationInvariant + shortest Trace
         └───────────┬───────────┘
                     │ no
                     ▼
         filter non-nil Transitions = Next(u)
                     │
         ┌───────────┴──────────────────────────────────────┐
         │ len(validTransitions) == 0                       │── yes (and !AllowDeadlock && !Terminal(u))
         └───────────┬──────────────────────────────────────┘         ──► ViolationDeadlock + Trace
                     │ no
                     ▼
         for each tr in validTransitions:
           if !visited[tr.Next.Key()]:
             check maxStates -> if len(visited) >= maxStates: ViolationStateLimit
             mark visited, record parent=(u, tr.Action), push onto queue
```

Why **BFS** instead of DFS? Because BFS visits states in strictly non-decreasing order of depth from `Init`. Consequently, the very first invariant violation or deadlock encountered is **mathematically guaranteed to have minimal trace length**. Notice also the ordering subtlety: checking invariants and deadlocks *when popping a node from the queue* (rather than only at enqueue) guarantees a depth-1 deadlock beats a depth-2 invariant violation even if the invariant-violating branch appeared earlier in `Next(s)`!

### Safety Invariants, Deadlocks & Cycle Termination

1. **Safety invariants (`Invariant`):** Predicates $P(s)$ asserting "nothing bad ever happens" across *every* reachable state, including depth-0 `Init` states.
2. **Deadlock freedom:** A state with zero outgoing valid transitions (`tr.Next != nil`) is a deadlock unless `spec.AllowDeadlock` is `true` or `spec.Terminal(s)` marks it as an intentional stopping state (e.g., `AllCommitted` or `AllAborted` in Two-Phase Commit).
3. **Canonical deduplication (`State.Key()`):** Protocols with loops (acquire → release → acquire) have infinite execution paths over a finite state space. Mapping every state to a canonical string `Key()` lets `visited` prune already-seen states so BFS terminates cleanly in $O(|V| + |E|)$ time. When a protocol grows unboundedly, `maxStates > 0` bounds exploration and reports `ViolationStateLimit` (`maxStates <= 0` means unlimited).

### Protocol 1: Non-Atomic vs. Atomic Distributed Lock (`LockSpec`)

Model two nodes (`0` and `1`) sharing `lock int` (`-1` = free, `0` or `1` = held by node), where each node progresses through phases such as `Idle -> Checking -> Acquired(CS) -> Idle`.
- **When `atomicAcquire == false`:** Checking `lock == -1` and writing `lock = id` are **two separate transitions**. Counterexample trace:
  `INIT (lock=-1, n0=Idle, n1=Idle)` → `n0 checks lock==-1` → `n1 checks lock==-1` → `n0 sets lock=0 (CS)` → `n1 sets lock=1 (CS)` → **`MutualExclusion` violated!**
- **When `atomicAcquire == true`:** Guarding `lock == -1` and setting `lock = id` in one atomic Compare-And-Swap transition prevents the interleaved read, so `Check` proves `MutualExclusion` holds across all reachable states.

### Protocol 2: Premature Abort in Two-Phase Commit (`TwoPhaseCommitSpec`)

Model a Coordinator (`Init`, `Prepared`/`Committed`/`Aborted`) and two Resource Managers (`RM0`, `RM1` in `Working`, `Prepared`, `Committed`, `Aborted`).
- **When `allowPrematureAbort == true`:** Even after an RM votes `Prepared` (promising to honor the Coordinator's outcome), it may unilaterally transition to `Aborted`. Meanwhile, seeing both `Prepared`, the Coordinator transitions to `Committed` and delivers `Commit` to the other RM — leaving one RM `Committed` and the other `Aborted`, violating **`Consistency`**!
- **When `allowPrematureAbort == false`:** Once `Prepared`, an RM must wait for the Coordinator's `Committed` or `Aborted` decision (`Working` RMs may still abort, forcing the Coordinator to `Aborted`). Every terminal state (`Terminal(s)`) ends cleanly in all-committed or all-aborted with zero deadlocks and zero `Consistency` violations.

### Failure Modes & Edge Cases

- **Duplicate or nil initial states:** `spec.Init` may list the same `Key()` twice; deduplicate `Init` states using `visited` before pushing so `StatesExplored` counts unique states accurately.
- **State-limit boundary (`maxStates`):** Check `len(visited) >= maxStates` *before* adding a new unique state (`maxStates == 5` on a 5-state chain must return `OK: true, StatesExplored: 5`, while `maxStates == 4` returns `ViolationStateLimit, StatesExplored: 4`).
- **Nil `Next` / nil `tr.Next`:** Filter `tr.Next == nil` transitions before counting outgoing edges; a state whose only listed transitions have `Next == nil` has zero valid transitions and triggers deadlock checking.
- **Trace replay validity:** Every returned `Trace` must begin with `TraceStep{Action: "INIT", State: initState}` and step through valid `spec.Next(prev)` transitions up to the violating/deadlocked state.
- **Immutability in `Next(s)`:** State structs in Go should be value types (or deep-copied) so returning multiple successor `Transition`s from `Next(s)` never mutates the parent state in `nodes` or other branches!

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 13-04
```

Open `work/13-04/checker.go` and implement, in pure stdlib Go:

1. **`Check(spec Spec, maxStates int) CheckResult`** — exhaustive BFS explorer with:
   - Depth-0 `Init` deduplication and invariant checking.
   - `visited` map keyed by `State.Key()`, `maxStates` limit enforcement (`<= 0` unlimited).
   - Pop-time invariant and deadlock checks (`!spec.AllowDeadlock && !(spec.Terminal != nil && spec.Terminal(s))`), tracking `MaxDepth` across popped states.
   - Parent-pointer trace reconstruction yielding `[{Action: "INIT", State: s0}, ...]` on any violation (`ViolationInvariant`, `ViolationDeadlock`, `ViolationStateLimit`).
2. **`LockSpec(atomicAcquire bool) Spec`** — two-node lock protocol with a `"MutualExclusion"` invariant that fails with a valid shortest counterexample when `atomicAcquire == false` and passes (`StatesExplored > 5`) when `atomicAcquire == true`.
3. **`TwoPhaseCommitSpec(allowPrematureAbort bool) Spec`** — Coordinator + 2 Resource Managers protocol with `"Consistency"` invariant and `Terminal` predicate that exposes split-outcome corruption when `allowPrematureAbort == true` and passes with zero deadlocks/violations when `false`.

Run the automated test suite:
```bash
./learn test 13-04
```

---

## 4. Further Reading
- [Paper Distillation: Time, Clocks, and the Ordering of Events in a Distributed System](../../../papers/lamport-clocks.md)
- [Paper Distillation: Raft Consensus](../../../papers/raft.md) — a protocol famously specified and model-checked in TLA+ to eliminate subtle leader-election and log-commitment bugs.
- Leslie Lamport, *Specifying Systems: The TLA+ Language and Tools for Hardware and Software Engineers* — the canonical reference on state-machine specs, invariants, and TLC explicit-state checking.
- Chris Newcombe et al., *How Amazon Web Services Uses Formal Methods* (CACM 2015) — how TLA+ caught multi-step bugs in DynamoDB, S3, and EBS before production rollout.
