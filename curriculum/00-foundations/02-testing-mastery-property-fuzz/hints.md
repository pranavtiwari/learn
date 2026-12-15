# Hints for 00-02: Testing Mastery: Unit, Property-Based & Fuzzing

## Level 1 — One Failure Predicate Everywhere

Write a single helper: a value "fails" if the callable raises any `Exception` *or* returns a falsy value. `check_property`, greedy shrinking, `shrink_towards_zero`, and `fuzz_bytes` all reuse it — that one definition is the whole oracle contract.

Keep every randomized decision on one `random.Random(seed)`. Never touch the global `random` module: reproducibility (same seed ⇒ identical run) is what the tests assert.

## Level 2 — Shrinking Loops

`check_property`: loop trials with `rng = random.Random(seed)`, remember the trial index so `trials_run = index + 1` on first failure. Then greedy-shrink: an inner `while` that scans `shrink(current)`, jumps to the first still-failing candidate, and rescans from scratch; stop when a full scan finds none. Skip a candidate equal to `current` so the loop cannot spin.

`shrink_towards_zero` for `value >= 0`: first test `0` — if it fails, return `0` immediately. Otherwise binary-search with invariant *lo passes, hi fails* (start `lo=0`, `hi=value`): probe the midpoint, move the matching bound, stop when `hi - lo == 1`, return `hi`.

`int_candidates`: return `[]` for `value <= 0`; else `[0, value // 2, value - 1]` deduplicated, excluding `value` itself.

## Level 3 — Mutation & Fuzz Loop Details

`mutate_bytes`: if `data` is empty, return `bytes([rng.randrange(256)])`. Otherwise apply `rng.randint(1, 3)` single mutations chosen by `rng.randrange(5)`: flip one bit (`buf[i] ^= 1 << rng.randrange(8)`), replace, insert, delete, truncate. Guard delete/truncate so the result is never empty (e.g. only delete when `len > 1`, truncate to at least 1 byte).

`fuzz_bytes`: list-ify `corpus` into a pool. For iteration `i`: if `i < len(corpus)` feed `corpus[i]` as-is (this guarantees a planted corpus bug is found on that exact iteration); else pick `rng.choice(pool)` (or `b""` if the pool is empty), mutate it, and append the mutant to the pool so later rounds can build on it. On failure return immediately with `iterations_run = i + 1`; after the loop return `passed=True` with `iterations_run=iterations`.
