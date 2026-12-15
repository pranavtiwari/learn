# Lesson 13-05: Linearizability Checking & Jepsen-Style Fault Harnesses

**Track:** `13-simulation-verification` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 105 min

---

## 1. Why This Matters

A concurrent register that "mostly" returns the last written value can still return a stale value after a write has *completed*. Clients reasonably assume: once `Write(1)` returns, a later `Read` sees `1` (or a newer value) — never `0`. If a node serves a replicated-but-not-yet-updated copy, that assumption breaks and higher-level invariants (leader election, config propagation, causal chains) break with it.

Testing with a handful of unit tests does not find this: the bug only appears for particular *interleavings* of concurrent calls. Jepsen-style testing records a full concurrent **history** — every invocation/response interval — under normal load plus a "nemesis" injecting faults (partitions, crashes, clock skew), then asks a checker: *does there exist a legal sequential ordering of these operations that explains every response?* That question is **linearizability**. This lesson builds the checker (Porcupine / Wing–Gong style backtracking search) plus the recorder harness that produces histories to feed it.

---

## 2. Core Mental Model

### Histories, precedence, linearization points

An operation is an interval `[Start, End)` with `Start < End` (logical timestamps here). For a read, `Value` is the observed value; for a write, `Value` is the value written (initial model value for any key is `0`).

Operation `j` **precedes** operation `i` in real time iff `ops[j].End <= ops[i].Start`. Preceding operations must appear earlier in any linearization; overlapping operations may be reordered. A **linearization point** is an instant inside each operation's interval at which it takes effect — the linearization is the operations sorted by those points.

```text
time ──────────────────────────────────────────────────────────────►

  W1 = write 1   [1, 4)          (overlaps R1: may linearize either side)
  R1 = read -> 0 [2, 3)          preceded by nothing, precedes nothing
       └─ inside R1: either before W1's point (reads 0) or after (reads 1)

  W1 = write 1   [1, 2) ──┐
  W2 = write 2      [3, 4)  ├─ W1.End (2) <= W2.Start (3): W1 precedes W2
  R  = read -> 1        [5, 6)  W2 precedes R, so R must read 2, not 1.

linearization:  W1 ──► W2 ──► R        (sequential spec: 0 ─1─► 1 ─2─► 2)
                points lie inside each interval, respecting precedence.
```

### The sequential specification as a state machine

The model is a map `map[string]int`, initially `0` for every key. Executing operations one at a time:

- **Write(k, v):** `model[k] = v`.
- **Read(k):** legal iff `model[k] == op.Value`.

A history is linearizable iff some permutation of its operations that respects precedence, run through this machine, makes every read legal.

### Wing–Gong backtracking search

Brute force over all `n!` permutations is hopeless even for `n = 14`. Wing & Gong's insight: build the order incrementally.

- **State:** the set of operations already placed (`done`), plus the current model map.
- **Available:** an operation not yet done whose every *predecessor* (per the rule above) is done. Only available operations may be placed next — this enforces precedence by construction.
- **Try available ops in deterministic order** (by `End`, then `ID`): a read whose value disagrees with the model is *pruned* immediately; a write is applied, recursed on, then undone.
- **Memoize failed states:** key = done-bitset + encoded model (sorted `key=value` pairs for all keys appearing in the history). Reaching the same `(done, model)` again by a different path cannot succeed if it failed before, so cache and prune.

This is still worst-case exponential (see §4 limits), but precedence plus read-pruning collapse the search enormously on realistic histories.

### The recorder harness (and the nemesis)

`Recorder` wraps a single-key `Register` (key `"x"`). It takes a mutex only to allocate `ID` and timestamps; the register call itself happens *outside* that lock, so concurrent goroutines naturally produce overlapping intervals — exactly the histories a checker must reason about. `History()` returns a copy sorted by `ID`.

`StaleRegister` models a nemesis-corrupted replica: after `SetStale(true)`, reads return a frozen old value even after writes complete. A manually sequenced history `Write(1)` completes → stale `Read` returns `0` must be **rejected** by the checker — this is the Jepsen aphorism failure mode, reduced to a unit test.

**Edge cases (spec is normative):** empty history is linearizable with an empty witness; duplicate IDs, `Start >= End`, or unknown `OpKind` make a history *invalid* — `ValidateHistory` reports the error and `CheckLinearizable` returns `(false, nil)` for invalid input. Only validate-first; never search an invalid history.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 13-05
```

Open `work/13-05/lincheck.go` and implement:

1. `OpKind` (`OpRead`, `OpWrite`) with `String()`; `Op{ID, Kind, Key, Value, Start, End}`; `ErrNotImplemented`.
2. `ValidateHistory(ops []Op) error` — unique IDs, `Start < End`, valid kinds; empty is valid.
3. `CheckLinearizable(ops []Op) (bool, []Op)` — Wing–Gong backtracking as above. Invalid history → `(false, nil)`; empty → `(true, [])`; non-linearizable → `(false, nil)`; linearizable → `(true, witness)` where `witness` is a copy of the ops in linearization order.
4. `IsLinearizable(ops []Op) bool` — convenience wrapper over `CheckLinearizable`.
5. `LinearizationValid(ops []Op, order []Op) bool` — an *independent* witness checker: `order` must be a permutation of `ops` (by ID, full op equality), respect all precedence pairs, and satisfy the sequential spec when simulated straightforwardly.
6. `Register` (`NewRegister(initial)`, `Read()`, `Write(v)`) — mutex-guarded single-key register; and `Recorder` (`NewRecorder()`, `Read(reg)`, `Write(reg, v)`, `History()`) recording intervals with sequential IDs from `0` and a monotonic logical clock (key `"x"`). `History()` returns a copy sorted by ID.
7. `StaleRegister` — `NewStaleRegister(initial)`, `Read()` (stale value if `SetStale(true)`), `Write(v)`, `SetStale(bool)`, `SetStaleValue(v)`.

Run the automated test suite and benchmark:

```bash
./learn test 13-05
./learn bench 13-05
```

---

## 4. Further Reading

- Jepsen, Kyle Kingsbury — *"Linearizability"* and the Jepsen aphorism series (jepsen.io/analyses): checker design and the stale-read failure catalog.
- Wing, J. M. & Gong, C. — *"Checking the Conformity of Concurrent System Executions to Specifications"* (1993): the original backtracking algorithm this lesson implements.
- The Porcupine linearizability checker (Ansel et al.): production Go library applying Wing–Gong search with minimization to KV-store histories — the model for this exercise.
- Herlihy & Wing — *"Linearizability: A Correctness Condition for Concurrent Objects"* (ACM TOPLAS, 1990): the defining paper.
- **Checker limits:** search is exponential in the number of *concurrent* (mutually overlapping) operations. Production checkers mitigate this by partitioning histories per key and minimizing failing histories; histories in the hundreds of overlapping ops remain out of reach. Deterministic candidate ordering (here: `End`, then `ID`) is for reproducibility, not completeness — any order is correct, but a good order finds witnesses fast.
