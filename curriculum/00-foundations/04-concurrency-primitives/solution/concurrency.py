"""Lesson 00-04 Reference Solution: BoundedQueue & WorkerPool."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any, Callable


class QueueClosedError(Exception):
    """Raised when operating on a closed BoundedQueue."""


class BoundedQueue:
    """Thread-safe FIFO queue with fixed capacity, timeouts, and graceful close."""

    def __init__(self, maxsize: int) -> None:
        if maxsize < 1:
            raise ValueError("maxsize must be >= 1")
        self._maxsize = maxsize
        self._buf: deque[Any] = deque()
        self._closed = False
        self._cond = threading.Condition()

    def __len__(self) -> int:
        with self._cond:
            return len(self._buf)

    def put(self, item: Any, timeout: float | None = None) -> None:
        deadline = None if timeout is None else (time.monotonic() + timeout)
        with self._cond:
            while len(self._buf) >= self._maxsize and not self._closed:
                remaining = None if deadline is None else (deadline - time.monotonic())
                if remaining is not None and remaining <= 0:
                    raise TimeoutError("BoundedQueue.put timed out")
                self._cond.wait(timeout=remaining)

            if self._closed:
                raise QueueClosedError("cannot put into a closed queue")

            self._buf.append(item)
            self._cond.notify_all()

    def get(self, timeout: float | None = None) -> Any:
        deadline = None if timeout is None else (time.monotonic() + timeout)
        with self._cond:
            while len(self._buf) == 0 and not self._closed:
                remaining = None if deadline is None else (deadline - time.monotonic())
                if remaining is not None and remaining <= 0:
                    raise TimeoutError("BoundedQueue.get timed out")
                self._cond.wait(timeout=remaining)

            if len(self._buf) == 0 and self._closed:
                raise QueueClosedError("queue is closed and empty")

            item = self._buf.popleft()
            self._cond.notify_all()
            return item

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()


class TaskFuture:
    """Thread-safe handle for the eventual result (or exception) of a submitted task."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._value: Any = None
        self._exc: BaseException | None = None

    def _set_result(self, value: Any) -> None:
        self._value = value
        self._event.set()

    def _set_exception(self, exc: BaseException) -> None:
        self._exc = exc
        self._event.set()

    def done(self) -> bool:
        return self._event.is_set()

    def result(self, timeout: float | None = None) -> Any:
        if not self._event.wait(timeout=timeout):
            raise TimeoutError("TaskFuture.result timed out")
        if self._exc is not None:
            raise self._exc
        return self._value


class WorkerPool:
    """Fixed-size worker thread pool backed by a BoundedQueue."""

    def __init__(self, num_workers: int, max_queue_size: int = 32) -> None:
        if num_workers < 1:
            raise ValueError("num_workers must be >= 1")
        self._queue = BoundedQueue(max_queue_size)
        self._workers = [
            threading.Thread(target=self._worker_loop, daemon=True, name=f"worker-{i}")
            for i in range(num_workers)
        ]
        for w in self._workers:
            w.start()

    def _worker_loop(self) -> None:
        while True:
            try:
                future, fn, args, kwargs = self._queue.get()
            except QueueClosedError:
                return
            try:
                res = fn(*args, **kwargs)
            except BaseException as exc:
                future._set_exception(exc)
            else:
                future._set_result(res)

    def submit(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> TaskFuture:
        future = TaskFuture()
        self._queue.put((future, fn, args, kwargs))
        return future

    def shutdown(self, wait: bool = True) -> None:
        self._queue.close()
        if wait:
            for w in self._workers:
                w.join()

    def __enter__(self) -> WorkerPool:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.shutdown(wait=True)
