# Hints for 02-04: Content-Addressed Incremental Build Runner

## Level 1 — Keys Are Digests of Everything Declared
Think of a cache key as a fingerprint of the *action*, not of any file's metadata. Hash the canonical JSON from the README: name, command as a list, toolchain, each source's SHA-256, and each dep's cache key. `json.dumps(payload, sort_keys=True)` makes insertion order irrelevant. The CAS is even simpler: the key is `sha256(content)` itself, so `put` dedups identical bytes for free and `get` on a dict gives you the required `KeyError` naturally.

## Level 2 — Topo Order First, Then Keys Flow Downhill
Restrict to the goals' transitive closure with a stack (raising `KeyError` for unknown goals/deps), then Kahn's algorithm with a heap of ready names for deterministic order; if the emitted order is shorter than the needed set, nodes remain → dependency cycle → `ValueError`. Walk that order once: compute each target's key from the already-computed dep keys, form per-output artifact keys `sha256(f"{key}:{output}")`, and consult the cache before ever calling the executor. Flatten effective inputs as dep outputs in `deps` order, then overlay own sources so sources win conflicts — and hand the executor a `dict(...)` copy.

## Level 3 — The Index Is the Only State That Matters
You need two levels: artifact key → content digest (the action-cache index, stored on the runner/store so a new runner on the same store still hits) and content digest → bytes (the CAS proper, via `put`/`get`). A target is cached only if *every* output hits; on any miss execute just the missing outputs, `put` their bytes, and record the digest. Call `validate_outputs(target, set(produced))` before reporting, so the hermetic contract is checked rather than assumed. Watch the trap: hashing timestamps or file names instead of content breaks the "touch without change stays cached" property the tests probe via a leaf-source edit.
