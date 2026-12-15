# Hints for 00-04: Concurrency: Bounded Queue & Worker Pool

## Level 1 — One `Condition` for Both Full & Empty
A `threading.Condition()` wraps a lock (`RLock` by default). You can use one `self._cond` (or two conditions sharing the same underlying lock `lock = threading.Lock(); self._not_empty = threading.Condition(lock); self._not_full = threading.Condition(lock)`).
Using one `self._cond` with `notify_all()` on `close()` and `notify()` on `put()`/`get()` is simple and deadlock-free! (If using one condition with both blocked producers and consumers, `notify_all()` prevents a producer-waking-producer lost-wakeup bug.)

## Level 2 — Handling Timeouts Correctly Across Multiple Wakeups
Compute a single deadline once before the `while` loop:
```python
deadline = None if timeout is None else (time.monotonic() + timeout)
```
Inside the `while` loop, compute `remaining = None if deadline is None else deadline - time.monotonic()`. If `remaining is not None and remaining <= 0`: raise `TimeoutError`. Then call `self._cond.wait(timeout=remaining)`.

## Level 3 — WorkerPool Shutdown & Exception Isolation
In `WorkerPool`:
- Start `num_workers` `threading.Thread`s running `_worker_loop`.
- In `_worker_loop`: loop `try: task = self._queue.get() except QueueClosedError: return`.
- Always catch `Exception as exc:` around `fn(*args, **kwargs)` and pass it to `future._set_exception(exc)` so one failing task never kills a worker thread!
- In `shutdown(wait=True)`: call `self._queue.close()`, and if `wait`, `t.join()` every worker thread.
