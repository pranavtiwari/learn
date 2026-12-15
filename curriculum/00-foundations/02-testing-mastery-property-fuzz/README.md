# Lesson 00-02: Testing Mastery: Unit, Property-Based & Fuzzing

**Track:** `00-foundations` | **Difficulty:** L1 (Foundations) | **Language:** Python | **Est. Time:** 60 min

---

## 1. Why This Matters

Example-based unit tests check the cases you already thought of. Bugs in production disproportionately live in the cases you did **not** think of: boundary values, empty inputs, state sequences, and malformed bytes fed to a parser.

Three complementary techniques close that gap:

- **Unit tests** pin known behavior: exact inputs, exact outputs, deterministic fakes instead of brittle mocks.
- **Property-based tests** state an *invariant* ("for all generated inputs, X holds") and let a seeded generator explore the input space for you.
- **Fuzzing** feeds mutated bytes to a target and treats any crash as a bug report. This is how parser and protocol bugs are found at scale (e.g. OSS-Fuzz).

This lesson builds all three ideas in miniature, in pure stdlib Python: a seeded property runner with greedy shrinking, and a seeded mutation fuzzer. Determinism is the through-line — the same seed must reproduce the same failure, or you cannot debug it.

---

## 2. Core Mental Model

### Example-Based vs Property-Based

| | Example-based | Property-based |
|---|---|---|
| Statement | `f(3) == 6` | `for all x, f(x) >= 0` |
| Cases | hand-picked | generated from a seed |
| Failure | one wrong example | a *counterexample* value |
| Next step | read the diff | **shrink** to a minimal failing case |

### Oracles & Invariants

A property needs an *oracle*: a way to judge output without re-implementing the system. Common oracles:

- **Invariant:** "the result is sorted", "length never exceeds capacity".
- **Round-trip:** `decode(encode(x)) == x`.
- **Differential / model:** compare against a simple reference model (e.g. `dict`, or a naive list implementation). Stateful tests extend this: generate a *sequence* of operations, apply them to both the real system and a model, and assert the observable states agree after every step. That is stateful model-based testing — catch ordering bugs that single-call properties miss.

### Shrinking

A raw counterexample like `x = 17` is hard to read. Shrinking greedily replaces it with smaller candidates that *still fail*:

```text
value=17 fails
 candidates(17) = [0, 8, 16]     0 passes, 8 FAILS -> take 8
 candidates(8)  = [0, 4, 7]      0,4 pass, 7 FAILS -> take 7
 candidates(7)  = [0, 3, 6]      6 FAILS            -> take 6
 candidates(6)  = [0, 3, 5]      5 FAILS            -> take 5
 candidates(5)  = [0, 2, 4]      all pass           -> stop: 5
```

Greedy shrink restarts from the first still-failing candidate each round. For integers with a threshold-style failure, `shrink_towards_zero` goes faster: binary-search the pass/fail boundary between `0` and the failing value (valid when failure is roughly monotonic past the boundary).

### Mutation Fuzzing

```text
corpus seeds ──► feed as-is ──► target(bytes)
      │                            │
      └──── mutate (flip bit,      │ raises / returns False
            replace, insert,       ▼
            delete, truncate)   failing input  (stop, report)
      mutants join the pool, pick a random base each round
```

Fuzzing needs no oracle beyond "must not crash / must not return `False`". Coverage-guided fuzzers (AFL, libFuzzer) keep inputs that reach new code; here the pool simply accumulates mutants so later rounds build on earlier ones.

### Failure Modes & Edge Cases

- A **raising predicate/target is a failure**, not a harness crash — that is often exactly the bug.
- Shrinking must terminate: exclude the current value itself from candidates.
- Mutation must never produce empty output (empty input yields one random byte), or targets that require ≥1 byte get false signals.
- Everything is driven by `random.Random(seed)`: same seed ⇒ same sequence ⇒ reproducible bug.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 00-02
```

Open `work/00-02/proptest.py` and implement, in pure stdlib Python:

1. `PropertyResult` / `FuzzResult` — frozen dataclasses carrying `passed`, the counterexample/failing input, how many trials/iterations ran, and the `seed`.
2. `check_property(generate, predicate, *, trials=100, seed=0, shrink=None)` — each trial draws `value = generate(rng)`; failure = predicate raises or returns falsy. On the first failure, if `shrink` is given, greedily minimize: repeatedly take the **first** candidate from `shrink(current)` that still fails and restart from it; stop when none fails. Return the minimal counterexample. If all trials pass, return `trials_run=trials`.
3. `int_candidates(value)` — for `value > 0`, the deduplicated list `[0, value // 2, value - 1]` excluding `value` itself; for `value <= 0`, nothing.
4. `shrink_towards_zero(value, predicate)` — minimal failing int between `0` and `value` inclusive via binary search; if `predicate(0)` also fails, return `0`. Exceptions count as failure.
5. `mutate_bytes(data, rng)` — apply 1–3 random mutations (flip a bit, replace a byte, insert a byte, delete a byte, truncate). Empty input returns a single random byte; output is always non-empty.
6. `fuzz_bytes(target, *, seed=0, iterations=100, corpus=())` — first feed each corpus seed as-is in order, then repeatedly pick a base from the pool (corpus plus accumulating mutants, falling back to `b""`) and mutate it. Failure = target raises or returns `False`; stop immediately and report that input. Deterministic given `seed`.

Run the automated test suite:
```bash
./learn test 00-02
```

---

## 4. Further Reading
- John Hughes, *QuickCheck: A Lightweight Tool for Testing Assertions* (ICFP 2000) — the original property-based testing paper, including shrinking.
- Koen Claessen & John Hughes, *Stateful testing* / QuickCheck state-machine testing model — sequences of commands checked against a model.
- Michal Zalewski, *American Fuzzy Lop* (2014) — coverage-guided mutation fuzzing.
- Python standard library: [`random`](https://docs.python.org/3/library/random.html) — seeded PRNGs are the reproducibility backbone of this lesson.
