# Lesson 00-04: Concurrency: Bounded Queue & Worker Pool

**Track:** `00-foundations` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 60 min

---

## 1. Why This Matters

Unbounded queues are one of the fastest ways to crash a production service. When producers accept requests faster than downstream workers or databases can drain them, an unbounded queue absorbs the backlog in RAM. Latency climbs linearly with queue depth (via Little's Law), clients hit timeouts and retry, retries amplify the backlog, and the process allocates until the OS out-of-memory (OOM) killer terminates it.

Naive concurrency shortcuts introduce subtler failures. Busy-waiting (`while len(q) == 0: pass`) burns 100% of a CPU core starving other threads; a bare mutex with `time.sleep()` adds artificial latency; pushing `None` as a shutdown sentinel breaks when callers legitimately enqueue `None`; and daemon worker threads drop in-flight writes during rolling restarts.

Building `BoundedQueue`, `TaskFuture`, and `WorkerPool` directly from `threading.Lock`, `threading.Condition`, and `collections.deque` reveals the mechanics behind Go's buffered channels, Java's `ArrayBlockingQueue`, and Rust's `mpsc::sync_channel`: monitor invariants, deadline accounting, and graceful draining.

---

## 2. Core Mental Model

### 2.1 Monitors, Condition Variables & Spurious Wakeups

A **monitor** pairs shared state with a mutex (`threading.Lock`) and wait queues (`threading.Condition`). Calling `Condition.wait()` atomically releases the lock and sleeps until another thread calls `notify()` or `notify_all()`, then reacquires the lock before returning.

Two rules govern every `Condition.wait()` call:

1. **Always check predicates in a `while` loop, never an `if` statement.** Between `notify()` and lock reacquisition, another thread can enter and consume the item (**lock stealing**), and operating systems can also emit **spurious wakeups**.
2. **Guard shared reads too.** `__len__` and `done()` must acquire the lock so readers never observe inconsistent state.

```python
with self._cond:
    while len(self._buf) == 0 and not self._closed:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("queue get timed out")
        self._cond.wait(timeout=remaining)
```

When producers and consumers share a single `Condition`, `notify()` wakes only **one** arbitrary waiter—so a consumer popping an item might wake another *consumer* instead of a blocked producer, leaving the producer stalled (**lost wakeup**). Use `notify_all()` on a shared `Condition` (or separate `not_full` / `not_empty` `Condition`s sharing one `RLock`).

### 2.2 Backpressure & Deadline Accounting

```text
Producers                           BoundedQueue (maxsize=N)                     Workers
  put(x) ──► [ full? wait on cond ] ──► [ item_0 | item_1 | ... ] ──► get() ──► fn(*args)
                   ▲                                                      │
                   └────────── consumer pops item & notifies ◄────────────┘
```

When `len(buf) == maxsize`, `put()` blocks until space opens or `timeout` expires. Convert any relative `timeout` into an **absolute monotonic deadline** once on entry:

```text
t = 0.00s   call put(x, timeout=0.50)  -> deadline = 100.50
t = 0.10s   woken up, slot stolen by rival producer
            remaining = 100.50 - 100.10 = 0.40s  (never reset to 0.50s!)
t = 0.50s   remaining <= 0             -> raise TimeoutError
```

Passing the original `timeout` to `wait()` inside the loop lets contention extend waits indefinitely; tracking `deadline - time.monotonic()` keeps timeouts exact.

### 2.3 Graceful Closing Without Poison Pills

Using `None` as a shutdown sentinel fails whenever `q.put(None)` is valid and never wakes producers blocked on a full queue. Track an explicit `_closed: bool` flag under `self._cond`:

| Operation | Queue Open (`_closed == False`) | Queue Closed (`_closed == True`) |
|---|---|---|
| `put(item)` | Wait while full; append & notify | Raise `QueueClosedError` immediately (or if closed mid-wait) |
| `get()` | Wait while empty; pop FIFO & notify | Drain buffered items first; raise `QueueClosedError` when empty |
| `close()` | Set `_closed = True`; `notify_all()` | Idempotent no-op |

Checking `len(self._buf) > 0` before `_closed` inside `get()` stops new submissions immediately while draining every already-enqueued item cleanly.

### 2.4 TaskFuture & WorkerPool Lifecycle

A `WorkerPool` connects `submit()` callers to `num_workers` background threads via a `BoundedQueue`:

```text
submit(fn) ──► TaskFuture() ──► queue.put((future, fn, args, kwargs))
                                      │
                                      ▼
worker thread:  queue.get() ──► try: res = fn(...) ──► future._set_result(res)
                                except Exception as e ──► future._set_exception(e)
                                      │
caller:         future.result(timeout) ◄┘  (returns res or re-raises e)
```

On `shutdown(wait=True)`, the pool closes the queue—so workers drain queued tasks and exit cleanly on `QueueClosedError`—and joins every worker thread when `wait=True`.

### Failure Modes & Edge Cases

- **Uncaught worker exceptions:** If an exception escapes a worker's loop, the pool permanently loses a worker until all futures hang. Catch `Exception` around `fn(*args, **kwargs)` and record it on `TaskFuture`.
- **`None` vs. pending in `TaskFuture`:** A task returning `None` succeeded; track `_done: bool`, `_result`, and `_exception` separately so `result()` distinguishes `None` from an incomplete or failed task.
- **Submit racing with shutdown:** Checking a pool `_closed` flag before `queue.put()` is safe as long as `shutdown()` closes the queue—concurrent `submit()` calls hit `QueueClosedError`.
- **Invalid constructor sizes & zero timeouts:** Validate `maxsize >= 1` and `num_workers >= 1` (`ValueError`). Support `timeout=0` as a non-blocking attempt (succeed immediately if ready, else `TimeoutError`).

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 00-04
```

Open `work/00-04/concurrency.py` and implement **without** `queue.Queue` or `concurrent.futures` (use `threading` and `collections.deque`):

1. `QueueClosedError(Exception)` — raised on `put()` into a closed queue or `get()` on a closed, empty queue.
2. `BoundedQueue(maxsize)` — thread-safe FIFO queue:
   - `__init__(maxsize)` (`ValueError` if `maxsize < 1`) and `__len__() -> int`.
   - `put(item, timeout=None)` — accepts `None`, blocks while full, raises `QueueClosedError` or `TimeoutError`.
   - `get(timeout=None)` — drains remaining items after `close()` before raising `QueueClosedError`; raises `TimeoutError` on expiry.
   - `close()` — sets closed state and wakes all waiting threads.
3. `TaskFuture` — `done() -> bool`, `result(timeout=None) -> Any` (returns value or re-raises stored exception, or `TimeoutError`), plus internal completion helpers.
4. `WorkerPool(num_workers, max_queue_size=32)` — validates `num_workers >= 1`, spawns worker threads, and implements `submit(fn, *args, **kwargs) -> TaskFuture`, `shutdown(wait=True)`, and `__enter__`/`__exit__`.

Run the automated test suite:
```bash
./learn test 00-04
```

---

## 4. Further Reading

- C. A. R. Hoare, *Monitors: An Operating System Structuring Concept* (CACM, 1974) — the original monitor and condition-variable formulation.
- Andrew D. Birrell, *An Introduction to Programming with Threads* (DEC SRC, 1989) — `while`-loop invariants and deadlock avoidance.
- Python standard library: [`threading`](https://docs.python.org/3/library/threading.html) and [`collections.deque`](https://docs.python.org/3/library/collections.html#collections.deque).
- [`../../../papers/the-tail-at-scale.md`](../../../papers/the-tail-at-scale.md) — why bounded queues and queueing delays govern tail latency.
