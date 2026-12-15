# Lesson 15-02: Fine-Grained Reactive Graph (Signals & Dependency Tracking)

**Track:** `15-frontend-crdts` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 01-04

> Reference: this is the dependency-tracking core behind SolidJS signals, Svelte 5 runes,
> Angular signals, and Vue's `ref`/`computed` — each is a production variant of the
> push-pull graph you build here.

---

## 1. Why This Matters

UI code is a huge derived-value problem: a cart total derives from items, a button's
disabled state derives from form validity, a chart derives from a filtered dataset.
Coarse approaches either re-render everything on any change (wasteful, flickery) or make
programmers hand-wire subscriptions (error-prone, stale). **Fine-grained reactivity**
solves this by tracking *which* reactive values each computation actually read, then
re-running only the affected computations — exactly the affected DOM nodes in Solid/Svelte,
exactly the affected effects here.

The hard part is not tracking; it is **glitches**. In a diamond dependency (one source
feeding two computeds that one effect reads together), a naive push-based system updates
one branch, fires the effect while the other branch is still stale, and briefly shows a
mixed, impossible state like `(new_a, old_b)`. Production signal libraries (Solid, Svelte,
Angular, Preact Signals) all solve this with the push-pull design in this lesson: *push*
dirty flags eagerly, *pull* fresh values lazily. You will build that runtime from scratch
and prove glitch-freedom with tests.

---

## 2. Core Mental Model

### 2.1 Three node kinds

- **`Signal`** — a mutable cell. The only source of change. `set()` with an equal value
  (`==`; exceptions during comparison count as "not equal") is a no-op.
- **`Computed`** — a cached derivation. Pure function of other signals/computeds; evaluated
  lazily on first read, cached until a dependency marks it dirty.
- **`Effect`** — a sink with side effects (`print`, DOM write, logging). Runs immediately,
  then re-runs whenever a tracked dependency changes. `dispose()` unsubscribes it forever.

```text
                    push: dirty flags               pull: fresh values
   Signal.set() ───────────────────────►  Computed(s) dirty
        │                                        Effect scheduled
        │                                              │
        ▼                                              ▼
   s = 1 ──► a = s*2 ──┐                    effect reads a.get(), b.get()
   s = 1 ──► b = s+10 ─┴─► Effect records (a, b) pairs
        │
        └─ all marking finishes BEFORE the effect runs, so the
           effect pulls (4, 12) after s.set(2) — never mixed (2, 12)
```

### 2.2 Automatic tracking: the observer stack

While a `Computed` or `Effect` body executes, that observer is pushed onto a module-level
stack. Every `Signal.get()` / `Computed.get()` records the stack top (the current observer)
in the source's subscriber set, and the source in the observer's dependency set — a
two-way edge. `peek()` skips this entirely. Because the stack top changes as nested
computeds recompute, each read is attributed to the innermost running observer.

Dependencies are **dynamic**: before every re-run, an observer drops *all* old
subscriptions, then re-captures whatever it actually reads this time. So
`x.get() if cond.get() else y.get()` stops reacting to `x` after `cond` flips to `False`,
with no manual unsubscribe bookkeeping.

### 2.3 Push-pull propagation and why diamonds cannot glitch

`Signal.set(v)` (non-equal) does two phases:

1. **Push.** Mark every transitive downstream `Computed` dirty (walking computed→computed
   and computed→effect edges, stopping at already-dirty nodes), and schedule each affected
   `Effect` exactly once. No user code runs in this phase.
2. **Flush.** Outside a `batch`, run scheduled effects synchronously — in creation order,
   each at most once per flush — before `set` returns. When an effect reads a dirty
   `Computed`, the computed recomputes *then* (pull), caching the fresh value.

Because all marking completes before any effect body runs, both diamond branches are
already stale-flagged when the effect pulls them; it can only ever observe values derived
from the same source version. Stopping at already-dirty computeds keeps marking linear in
the affected subgraph and prevents redundant effect scheduling.

### 2.4 `batch()`: defer effects, not freshness

`batch()` is a nestable context manager with a depth counter. Inside it, `set` still
stores and marks dirty (so `Computed.get()` inside the block returns **fresh** pulled
values), but effect flushing is deferred until the outermost exit, which flushes each
scheduled effect once. This is Solid's `batch` / Svelte's `untrack`-adjacent update
coalescing: N writes, 1 effect run. If the block raises, the depth is restored and the
outermost exit still flushes.

### 2.5 Edge cases (explicit)

- `set` with an equal value: no store notification, no effect run.
- Reading outside any observer (`s.get()` at top level): just returns the value.
- `update(fn)` reads the current value **untracked** (`peek`), then `set(fn(old))`.
- `dispose()` is idempotent and also cancels a pending batched run.
- An effect that sets a signal during a flush re-schedules into the same flush loop
  (guard against infinite self-triggering loops in your own effects).
- Computeds that are never read never compute — laziness is observable via call counts.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 15-02
```

Open `work/15-02/reactive.py` and implement, in pure stdlib Python 3.9+:

1. **`Signal(value)`**
   - `get()` — return value; subscribe the current observer (if any).
   - `peek()` — return value without subscribing.
   - `set(value)` — if `value == old` (guard exceptions from `==`: treat as unequal),
     return silently. Otherwise store, mark transitive downstream computeds dirty and
     schedule downstream effects, then — outside `batch` — flush effects synchronously
     before returning.
   - `update(fn)` — `set(fn(current))` with the current value read untracked.
   - `__repr__` showing the value.
2. **`Computed(fn)`** — `get()` subscribes the current observer, then recomputes lazily
   iff dirty (drop old deps, run `fn` with itself as current observer, cache result).
   `peek()` recomputes iff dirty but does not subscribe the caller. Initially dirty.
3. **`Effect(fn)`** — run `fn` immediately with fresh tracking. `dispose()` unsubscribes
   all sources and cancels any pending run; calling it twice is fine. Scheduled effects
   flush in creation order, de-duplicated to at most one run per flush.
4. **`batch()`** — context manager; nested depth counter; only the outermost exit flushes.
   `Computed.get()` inside a batch still returns fresh values.

Semantics to get exactly right (all tested): diamond reads never mix old/new branch
values; conditional branches drop stale subscriptions when the condition flips (and
re-subscribe when it flips back); repeated `Computed.get()` without a dependency change
does not call `fn` again; `set` of an equal value causes zero effect runs; effects run
once initially, synchronously after each effective `set`, and once per outermost batch
regardless of how many sets happened inside.

Run the test suite:

```bash
./learn test 15-02
```

---

## 4. Further Reading

- SolidJS documentation, "Reactivity" / signals primer — `createSignal`, `createMemo`,
  `createEffect`, and `batch` semantics this lesson mirrors in Python.
- Svelte documentation, "Runes" (`$state`, `$derived`, `$effect`) — the same push-pull
  graph with compile-time sugar; see also the Svelte blog post "What is a signal?"
- Angular documentation, "Signals" — input/computed/effect APIs and the equality-check
  (`Object.is`) convention for suppressing no-change notifications.
- Ryan Carniato (Solid author), talks/posts on fine-grained reactivity and glitch-freedom
  in diamond dependency graphs.
