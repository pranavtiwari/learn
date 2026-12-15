# Lesson 00-04: Concurrency: Bounded Queue & Worker Pool

**Track:** `00-foundations` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 60 min

---

## 1. Why This Matters

Unbounded queues are one of the fastest ways to crash a production service: when producers outpace consumers, memory grows until the OOM killer terminates the process.

Reliable concurrent systems rely on three building blocks:
1. **Mutual Exclusion (`Lock`) + Condition Variables (`Condition`)**: Let threads sleep efficiently until state changes, instead of burning CPU in spin loops.
2. **Bounded Queues & Backpressure**: Block (or time out) fast producers when the queue is full so the system stays within memory limits.
3. **Graceful Shutdown**: Drain already-enqueued work cleanly without leaking threads or deadlocking blocked callers.

---

## 2. Core Mental Models

### Condition Variables & Spurious Wakeups
Never check a condition with `if` before `wait()`—always use a `while` loop!
Between the moment a producer calls `notify()` and the consumer reacquires the lock, another thread may have stolen the item, or the OS may issue a spurious wakeup:
```python
with self._cond:
    while len(self._buf) == 0 and not self._closed:
        if not self._cond.wait(timeout=remaining):
            raise TimeoutError("queue get timed out")
```

### Graceful Queue Closing (Why Poison Pills Aren't Enough)
A classic bug is pushing `None` onto a queue as a sentinel—then `q.put(None)` breaks!
Instead, track a dedicated `self._closed: bool` flag under `self._cond`:
- `put(item)`: if `self._closed` is true (or becomes true while waiting), raise `QueueClosedError`.
- `get()`: if `self._buf` still has items, return the next item **even if `self._closed` is true** (drain remaining work!). Only raise `QueueClosedError` once `self._closed and len(self._buf) == 0`.
- `close()`: set `self._closed = True` and call `self._cond.notify_all()` so every waiting producer and consumer wakes up immediately.

### WorkerPool & Futures
- `submit(fn, *args, **kwargs)` wraps the task in a `TaskFuture` and puts `(future, fn, args, kwargs)` onto the `BoundedQueue`.
- Each worker loops: `get()` a task, execute `fn(*args, **kwargs)` inside `try/except`, store either the return value or exception into `future`, and mark `future` complete.
- `shutdown(wait=True)` closes the queue (so no new tasks are accepted, while queued tasks finish draining) and optionally `join()`s all worker threads.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 00-04
```

Open `work/00-04/concurrency.py` and implement **without** using `queue.Queue` or `concurrent.futures.ThreadPoolExecutor`:
1. `BoundedQueue(maxsize)` — `put(item, timeout=None)`, `get(timeout=None)`, `close()`, `__len__()`.
2. `TaskFuture` — `result(timeout=None)`, `done()`, plus internal completion helpers.
3. `WorkerPool(num_workers, max_queue_size)` — `submit(fn, *args, **kwargs)`, `shutdown(wait=True)`, `__enter__`/`__exit__`.

Run the automated test suite:
```bash
./learn test 00-04
```
