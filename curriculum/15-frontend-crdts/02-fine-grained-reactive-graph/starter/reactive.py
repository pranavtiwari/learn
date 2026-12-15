"""Lesson 15-02: Fine-grained reactive graph (starter).

Implement a push-pull, glitch-free signals runtime:

* ``Signal``   -- a mutable value; ``get`` tracks, ``peek`` does not.
* ``Computed`` -- a lazily recomputed, cached derivation.
* ``Effect``   -- runs immediately and re-runs when tracked deps change.
* ``batch()``  -- defers effect flushing to the outermost block exit.

Hints on the intended design (see README/hints.md): keep a module-level
observer stack. While a ``Computed``/``Effect`` body runs it sits on
top of the stack, and every tracked read subscribes it to the read
source. ``Signal.set`` pushes dirty flags transitively through
``Computed`` -> ``Computed``/``Effect`` edges *before* any effect runs;
effects then *pull* fresh computed values -- that is what makes the
diamond dependency glitch-free. Before each re-run, an observer drops
all stale subscriptions so dynamic branches re-track correctly.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Callable, Iterator


class Signal:
    """A mutable reactive value."""

    def __init__(self, value: Any) -> None:
        self._value = value
        self._subscribers: set = set()

    def get(self) -> Any:
        """Return the value, tracking the current observer."""
        raise NotImplementedError("TODO: implement Signal.get")

    def peek(self) -> Any:
        """Return the value without tracking."""
        raise NotImplementedError("TODO: implement Signal.peek")

    def set(self, value: Any) -> None:
        """Store ``value`` (no-op if equal) and notify downstream."""
        raise NotImplementedError("TODO: implement Signal.set")

    def update(self, fn: Callable[[Any], Any]) -> None:
        """Replace the value with ``fn(current)`` read untracked."""
        raise NotImplementedError("TODO: implement Signal.update")

    def __repr__(self) -> str:
        return f"Signal({self._value!r})"


class Computed:
    """A lazily evaluated, cached derivation."""

    def __init__(self, fn: Callable[[], Any]) -> None:
        self._fn = fn
        self._value: Any = None
        self._dirty = True
        self._deps: set = set()
        self._subscribers: set = set()

    def get(self) -> Any:
        """Return the (possibly recomputed) value, tracking the observer."""
        raise NotImplementedError("TODO: implement Computed.get")

    def peek(self) -> Any:
        """Return the (possibly recomputed) value without tracking."""
        raise NotImplementedError("TODO: implement Computed.peek")

    def __repr__(self) -> str:
        return "Computed(...)"


class Effect:
    """Runs ``fn`` immediately and re-runs it when tracked deps change."""

    def __init__(self, fn: Callable[[], Any]) -> None:
        self._fn = fn
        self._deps: set = set()
        self._disposed = False
        raise NotImplementedError("TODO: implement Effect (run fn immediately)")

    def dispose(self) -> None:
        """Unsubscribe from all sources; idempotent."""
        raise NotImplementedError("TODO: implement Effect.dispose")


@contextmanager
def batch() -> Iterator[None]:
    """Defer effect flushing until the outermost ``batch`` exits."""
    raise NotImplementedError("TODO: implement batch")
