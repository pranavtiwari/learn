# Hints for 15-02: Fine-Grained Reactive Graph (Signals & Dependency Tracking)

## Level 1 — The Observer Stack & Two-Way Edges

Keep three pieces of module state: a list used as the observer stack
(`_current_observer()` = top of stack or `None`), a batch-depth counter,
and a pending-effects set. Every reactive source (Signal and Computed)
owns `_subscribers`; every observer (Computed and Effect) owns `_deps`.

Any tracked read is the same two lines: add the stack-top observer to the
source's `_subscribers`, and add the source to the observer's `_deps`.
`peek()` is just "return the value, skip those two lines". Nested
computeds work for free because recomputing pushes the computed itself,
so reads inside it are attributed to it, not to the outer effect.

## Level 2 — Push Dirty Flags First, Flush Effects After

The glitch-free trick is ordering inside `Signal.set`:

1. Equality guard: if `new == old` (wrap in try/except; an exception
   means "not equal"), return without notifying anyone.
2. Store the new value.
3. **Push phase:** notify subscribers. A Computed's `_mark_dirty` sets
   its flag and notifies *its* subscribers recursively — but returns
   early if already dirty (downstream was already notified then). An
   Effect's `_mark_dirty` only *schedules* itself in the pending set;
   it must not run user code yet.
4. **Flush phase:** if batch depth is 0, run pending effects sorted by a
   creation counter. The effect pulls fresh values from dirty computeds.

If effects ran during step 3, the second diamond branch would still hold
its old cached value — that mixed read is exactly the glitch. Effects
that set signals mid-flush should re-enter the same flush loop (pending
set checked until empty), not recurse into a nested flush.

For batching: increment the depth counter on entry; decrement in a
`finally`; flush only when it reaches 0. Computeds stay pull-fresh
inside a batch — only the flush is deferred.

## Level 3 — Dynamic Dependencies, Disposal & Recompute Hygiene

Before a Computed recomputes or an Effect re-runs, unsubscribe the
observer from *every* source in its old `_deps` set, clear the set, then
run the body with the observer pushed. Conditional branches then
re-subscribe only to what they actually read this run — flipping `cond`
away from `x` automatically stops `x.set(...)` from re-triggering.

```python
def _run(self):                      # Effect (same shape for Computed)
    for src in self._deps:
        src._subscribers.discard(self)
    self._deps.clear()
    _observer_stack.append(self)
    try:
        self._fn()
    finally:
        _observer_stack.pop()        # restore even if fn raises
```

Pitfalls: (a) snapshot subscriber sets (`list(...)`) before iterating —
re-runs mutate them; (b) `dispose()` must unsubscribe, mark disposed,
and discard itself from the pending set, and be safe to call twice;
(c) `update(fn)` must read via `peek()`, or the calling effect would
subscribe to that signal and loop; (d) a Computed that raises during
recompute should stay dirty so the next `get()` retries, with the
observer stack restored via `try/finally`.
