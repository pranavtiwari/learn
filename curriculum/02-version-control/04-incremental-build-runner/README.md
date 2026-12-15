# Lesson 02-04: Content-Addressed Incremental Build Runner — Mini Bazel / Make

**Track:** `02-version-control` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min | **Prerequisites:** 02-01 (Git Internals), 01-04 (Hashing & Content Addressing)

> Reference: `guides/lesson-authoring-guidelines.md`; builds on the CAS and Merkle-DAG ideas from 02-01.

---

## 1. Why This Matters

`make` decides "rebuild or not?" by comparing *file modification times*. That heuristic is fast and wrong in both directions: touch a file without changing it and make rebuilds the world; restore an older file with a newer timestamp and make silently ships stale artifacts. Worse, make has no notion of *declared* inputs/outputs, so a rule that secretly reads a file outside its declared prerequisites produces non-reproducible results depending on machine state.

Modern build systems (Bazel, Buck) inverted the question. Instead of asking "did something change since last time?", they ask: **"have I ever run this exact action with these exact inputs?"** An action is identified by a *content digest* of everything it declares it reads — source contents, the command line, the toolchain version, and (recursively) the identities of its dependencies' actions. If that digest appears in the cache, the outputs are reused bit-for-bit; if not, the action runs once and its outputs are stored under their own content digests. Three properties fall out:

- **Zero unnecessary rebuilds:** unchanged inputs — however their timestamps moved — hit the cache.
- **Exactly the necessary rebuilds:** change one leaf source and the digest propagates: leaf re-runs, and every transitive dependent's key changes because its dependency-key map changed.
- **Hermeticity:** an action can only read its declared inputs (passed in explicitly) and can only produce its declared outputs. Undeclared IO is a contract violation, not a silent source of flakiness.

You will build that runner in memory: a tiny CAS, a cache-key function, and a DAG executor. Replace the fake executor with real subprocess calls and the in-memory dict with a disk/remote store and you have the skeleton of Bazel's local action cache.

---

## 2. Core Mental Model

### Content Addressing (Recap from 01-04 / 02-01)

A `ContentAddressableStore` (CAS) maps `sha256(content) -> content`. Identical content deduplicates for free, a digest *is* an integrity check, and no name can be forged to point at different bytes. `put` returns the digest; `get` raises `KeyError` for a missing digest; `__contains__` / `__len__` complete the mapping feel.

### The Build Graph and Cache Keys

A `Target` declares everything about one action:

```python
Target(name, sources: Mapping[str, bytes], deps=(), command=(), outputs=())
```

`sources` is the target's own input files (name → content bytes); `deps` names other targets whose outputs this action consumes; `outputs` must be non-empty (else `ValueError`, as for an empty `name`).

```text
                    cache_key(app) ── includes ──> cache_key(lib1), cache_key(lib2)
                         |
              sources:{main.c}   command:("link",...)   toolchain:"mini-build 1.0"
                         |
        ┌────────────────┴────────────────┐
        v                                 v
  cache_key(lib1)                   cache_key(lib2)
        |                                 |
   deps:{base: key}                  deps:{base: key}
        |                                 |
        └──────────────┬──────────────────┘
                       v
                 cache_key(base) = hash(sources, command, toolchain, deps={})

  per output:  artifact_key = sha256(f"{cache_key}:{output_name}")
               CAS hit  -> reuse bytes        CAS miss -> execute, put bytes
```

`cache_key(target, dep_keys, toolchain="mini-build 1.0")` is the SHA-256 of the canonical JSON of:

```json
{"name": ..., "command": [...], "toolchain": ...,
 "sources": {"file": "<sha256 of its content>", ...},
 "deps": {"<dep>": "<that dep's cache_key>", ...}}
```

serialized with `json.dumps(..., sort_keys=True).encode()`. Canonicalization matters: dict insertion order must not change the key, so `sort_keys` does the work for `sources` and `deps` alike. A dep missing from `dep_keys` raises `KeyError` — you cannot key an action before its dependencies are keyed. Because each key embeds its deps' keys, **a change anywhere upstream changes every downstream key**, which is precisely the "rebuild exactly what changed" property.

### Execution: DAG Order, Effective Inputs, Hermeticity

`BuildRunner.build(targets, goals)`:

1. **Restrict:** keep only the transitive closure of `goals`. Unknown goal or dep → `KeyError`.
2. **Order:** Kahn's algorithm with a sorted ready-set (deps before dependents, deterministic tie-break by name). Leftover nodes mean a cycle → `ValueError`. (Real runners parallelize independent ready targets; here the topo order is the *contract* — it is a valid parallel schedule linearized deterministically, and `executed`/`cached` report in this order.)
3. **For each target, in order:** compute its cache key from already-computed dep keys, then for each declared output form `sha256(f"{cache_key}:{output}")`. If that artifact is in the cache, reuse the stored bytes; otherwise call the executor.
4. **Effective inputs** are flattened into one `dict[str, bytes]`: start with each dep's outputs (in `deps` order), then overlay the target's own `sources` — **own sources win** on a name conflict. The executor receives a *copy* of this dict, so it cannot mutate the runner's view.
5. **Executor contract:** `executor(command, inputs, output_name) -> bytes` produces exactly one declared output per call. Because it only ever sees declared inputs and is only asked for declared outputs, undeclared IO is impossible by construction in the runner; `validate_outputs(target, produced)` enforces the same contract explicitly — raise `HermeticError` unless the produced set equals the declared set — for executors that produce a whole mapping at once.
6. **Report:** `BuildResult(outputs, executed, cached)` — outputs keyed by target name; `executed`/`cached` in topo order, each built target in exactly one of them (a target is *cached* only if every output hit).

The `default_executor` is a deterministic fake tool: SHA-256 over the command, the sorted inputs, and the output name, returned as hex bytes. Tests inject counting executors with the same signature to observe exactly what would have run.

**Bazel analogy:** cache key ≈ Bazel's *action key* (command line + input digests + toolchain); the CAS ≈ Bazel's content-addressable artifact store; the artifact-key→digest index ≈ the action-cache index mapping an action key to its output digests. Bazel additionally distributes both over a network and executes actions in sandboxes — the hermeticity contract here is the same idea at toy scale.

Edge cases to honor: empty `goals` builds nothing; duplicate goals build once; a target appearing in `targets` but not reachable from any goal is never keyed, executed, or reported.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 02-04
```

Open `work/02-04/buildrunner.py` and implement, using only the Python 3.9+ standard library (`hashlib`, `json`, `heapq`, `dataclasses`):

1. `HermeticError` — exception for undeclared/missing outputs.
2. `Target` — frozen dataclass as above; `__post_init__` raises `ValueError` for an empty name or empty `outputs` (scaffolded for you).
3. `ContentAddressableStore` — `put(content) -> sha256 hex digest`, `get(digest)` (`KeyError` if missing), `__contains__`, `__len__`.
4. `default_executor(command, inputs, output_name) -> bytes` — deterministic SHA-256 over command + sorted inputs + output name (hex-encoded bytes).
5. `cache_key(target, dep_keys, toolchain="mini-build 1.0")` — SHA-256 of the canonical JSON specified in §2; `KeyError` if a dep has no key.
6. `validate_outputs(target, produced)` — `HermeticError` unless `produced == set(target.outputs)`.
7. `BuildResult` — dataclass with `outputs`, `executed`, `cached`.
8. `BuildRunner(store=None, executor=default_executor, toolchain="mini-build 1.0")` with `build(targets, goals)` implementing restriction, deterministic topo order (`KeyError` unknowns, `ValueError` cycles), per-output artifact caching, effective-input flattening (dep outputs, then own sources win), and copy-on-pass to the executor. A fresh runner sharing an existing store must still hit previously cached artifacts.

Run the automated test suite:

```bash
./learn test 02-04
```

---

## 4. Further Reading

- Bazel documentation, *Concepts: The Build Language / Actions* and *Remote Caching* — action keys, the content-addressable store, and hermetic toolchains in production.
- Bazel documentation, *Build Encyclopaedia: Rule reference* — how declared `srcs`/`deps`/`outs` map to the contracts in this lesson.
- *Working Backwards: Build Systems à la Carte* (M. Berndl et al., draft) — the theory of build correctness, including the "undeclared dependencies" failure mode.
