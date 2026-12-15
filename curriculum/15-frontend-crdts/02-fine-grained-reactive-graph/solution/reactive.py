"""Lesson 15-02: Fine-grained reactive graph (solution).

Push-pull signals runtime:

* **Push** -- ``Signal.set`` eagerly marks transitive downstream
  ``Computed`` nodes dirty and schedules downstream ``Effect`` nodes.
* **Pull** -- ``Computed`` nodes (and therefore effects reading them)
  recompute lazily on ``get()`` only if dirty.

Because all dirty marking finishes before any effect runs, and effects
*pull* fresh computed values when they re-run, a diamond dependency can
never observe a mix of old and new values (glitch-free).

Dependency tracking uses a module-level observer stack: while a
``Computed`` or ``Effect`` body runs, it is pushed on the stack, and
every ``Signal.get`` / ``Computed.get`` records the top-of-stack
observer as a subscriber of the read source.  Before each re-run the
observer unsubscribes from all of its previous sources, so conditional
branches naturally drop stale subscriptions.
"""

from __future__ import annotations

import itertools
from contextlib import contextmanager
from typing import Any, Callable, Iterator

# ---------------------------------------------------------------------------
# Runtime state (module-global; this is a single-threaded teaching runtime)
# ---------------------------------------------------------------------------

_observer_stack: list = []
_batch_depth = 0
_flushing = False
_pending_effects: set = set()
_effect_counter = itertools.count()


def _current_observer() -> Any:
    """Return the observer currently tracking reads, or ``None``."""
    return _observer_stack[-1] if _observer_stack else None


def _track(source: Any) -> None:
    observer = _current_observer()
    if observer is not None:
        source._subscribers.add(observer)
        observer._deps.add(source)


def _unsubscribe_all(observer: Any) -> None:
    for source in observer._deps:
        source._subscribers.discard(observer)
    observer._deps.clear()


def _flush_effects() -> None:
    """Run scheduled effects in creation order, each at most once per pass.

    Deferred while inside :func:`batch` or while already flushing (an
    effect that sets a signal re-schedules effects into the same flush).
    """
    global _flushing
    if _batch_depth > 0 or _flushing:
        return
    _flushing = True
    try:
        while _pending_effects:
            due = sorted(_pending_effects, key=lambda e: e._seq)
            for effect in due:
                _pending_effects.discard(effect)
            for effect in due:
                if not effect._disposed:
                    effect._run()
    finally:
        _flushing = False


# ---------------------------------------------------------------------------
# Signal
# ---------------------------------------------------------------------------


class Signal:
    """A mutable reactive value.

    ``get()`` subscribes the currently-running observer (if any);
    ``peek()`` reads without subscribing.  ``set()`` is a no-op when the
    new value compares equal (``==``) to the old one.
    """

    def __init__(self, value: Any) -> None:
        self._value = value
        self._subscribers: set = set()

    def get(self) -> Any:
        """Return the value, tracking the current observer as a subscriber."""
        _track(self)
        return self._value

    def peek(self) -> Any:
        """Return the value without tracking."""
        return self._value

    def set(self, value: Any) -> None:
        """Store ``value`` and notify downstream (unless equal to current).

        Downstream computeds are marked dirty transitively and effects
        are scheduled first; only then -- outside a batch -- are effects
        flushed synchronously, before ``set`` returns.
        """
        try:
            equal = bool(value == self._value)
        except Exception:
            equal = False
        if equal:
            return
        self._value = value
        for subscriber in list(self._subscribers):
            subscriber._mark_dirty()
        _flush_effects()

    def update(self, fn: Callable[[Any], Any]) -> None:
        """Replace the value with ``fn(current)`` read *untracked*."""
        self.set(fn(self.peek()))

    def __repr__(self) -> str:
        return f"Signal({self._value!r})"


# ---------------------------------------------------------------------------
# Computed
# ---------------------------------------------------------------------------


class Computed:
    """A lazily evaluated, cached derivation from other reactive sources.

    The function runs on the first ``get()`` (or ``peek()``), its result
    is cached, and it recomputes only after a dependency has marked it
    dirty.  Dependencies are re-captured on every recomputation.
    """

    def __init__(self, fn: Callable[[], Any]) -> None:
        self._fn = fn
        self._value: Any = None
        self._dirty = True
        self._deps: set = set()
        self._subscribers: set = set()

    def get(self) -> Any:
        """Return the (possibly recomputed) value, tracking the observer."""
        _track(self)
        if self._dirty:
            self._recompute()
        return self._value

    def peek(self) -> Any:
        """Return the (possibly recomputed) value without tracking."""
        if self._dirty:
            self._recompute()
        return self._value

    def _recompute(self) -> None:
        _unsubscribe_all(self)
        _observer_stack.append(self)
        try:
            value = self._fn()
        finally:
            _observer_stack.pop()
        self._value = value
        self._dirty = False

    def _mark_dirty(self) -> None:
        if self._dirty:
            return  # downstream already notified when it first went dirty
        self._dirty = True
        for subscriber in list(self._subscribers):
            subscriber._mark_dirty()

    def __repr__(self) -> str:
        state = "dirty" if self._dirty else repr(self._value)
        return f"Computed({state})"


# ---------------------------------------------------------------------------
# Effect
# ---------------------------------------------------------------------------


class Effect:
    """A side-effecting observer that re-runs when its dependencies change.

    The function runs immediately on construction, capturing its
    dependencies dynamically.  ``dispose()`` unsubscribes everything and
    stops all future runs; it is idempotent.
    """

    def __init__(self, fn: Callable[[], Any]) -> None:
        self._fn = fn
        self._deps: set = set()
        self._disposed = False
        self._seq = next(_effect_counter)
        self._run()

    def _run(self) -> None:
        if self._disposed:
            return
        _unsubscribe_all(self)
        _observer_stack.append(self)
        try:
            self._fn()
        finally:
            _observer_stack.pop()

    def _mark_dirty(self) -> None:
        if not self._disposed:
            _pending_effects.add(self)

    def dispose(self) -> None:
        """Unsubscribe from all sources; safe to call more than once."""
        if self._disposed:
            return
        self._disposed = True
        _unsubscribe_all(self)
        _pending_effects.discard(self)


# ---------------------------------------------------------------------------
# batch
# ---------------------------------------------------------------------------


@contextmanager
def batch() -> Iterator[None]:
    """Defer effect flushing until the outermost ``batch`` block exits.

    Signal writes inside the block still mark computeds dirty, so a
    ``Computed.get()`` inside the block pulls fresh values; only effect
    re-runs are deferred (and de-duplicated to one run per effect).
    Batches nest: only the outermost exit flushes.
    """
    global _batch_depth
    _batch_depth += 1
    try:
        yield
    finally:
        _batch_depth -= 1
        if _batch_depth == 0:
            _flush_effects()
