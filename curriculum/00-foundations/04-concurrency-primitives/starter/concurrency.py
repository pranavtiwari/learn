"""Lesson 00-04: Concurrency Primitives (BoundedQueue & WorkerPool).

NOTE: Implement directly using `threading` (`Lock` / `Condition` / `Event` / `Thread`)
and `collections.deque`. Do NOT use `queue.Queue` or `concurrent.futures`.
"""

from __future__ import annotations

from typing import Any, Callable


class QueueClosedError(Exception):
    """Raised when operating on a closed BoundedQueue."""


class BoundedQueue:
    """Thread-safe FIFO queue with fixed capacity, timeouts, and graceful close."""

    def __init__(self, maxsize: int) -> None:
        if maxsize < 1:
            raise ValueError("maxsize must be >= 1")
        self._maxsize = maxsize

    def __len__(self) -> int:
        raise NotImplementedError("TODO: implement __len__")

    def put(self, item: Any, timeout: float | None = None) -> None:
        """Enqueue item, blocking while full. Raises QueueClosedError or TimeoutError."""
        raise NotImplementedError("TODO: implement put")

    def get(self, timeout: float | None = None) -> Any:
        """Dequeue oldest item, blocking while empty. Raises QueueClosedError when closed and empty."""
        raise NotImplementedError("TODO: implement get")

    def close(self) -> None:
        """Mark queue closed and wake all waiting producers and consumers."""
        raise NotImplementedError("TODO: implement close")


class TaskFuture:
    """Thread-safe handle for the eventual result (or exception) of a submitted task."""

    def __init__(self) -> None:
        pass

    def done(self) -> bool:
        """Return True once the task has finished (succeeded or failed)."""
        raise NotImplementedError("TODO: implement done")

    def result(self, timeout: float | None = None) -> Any:
        """Wait for completion and return the result, or re-raise the task's exception."""
        raise NotImplementedError("TODO: implement result")


class WorkerPool:
    """Fixed-size worker thread pool backed by a BoundedQueue."""

    def __init__(self, num_workers: int, max_queue_size: int = 32) -> None:
        if num_workers < 1:
            raise ValueError("num_workers must be >= 1")
        raise NotImplementedError("TODO: implement WorkerPool.__init__")

    def submit(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> TaskFuture:
        """Submit work to the pool and return a TaskFuture."""
        raise NotImplementedError("TODO: implement submit")

    def shutdown(self, wait: bool = True) -> None:
        """Stop accepting new tasks, drain queued tasks, and optionally join workers."""
        raise NotImplementedError("TODO: implement shutdown")

    def __enter__(self) -> WorkerPool:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.shutdown(wait=True)
