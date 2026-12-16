# Lesson 03-03: Event Loops, Non-Blocking I/O & Async Runtimes

**Track:** `03-systems-os` | **Difficulty:** L3 (Systems Engineer) | **Language:** Rust | **Est. Time:** 90 min

> Reference: `../01-bits-memory-binary-serialization/README.md` for byte-level `TcpStream` handling; the Rust std `Future`/`Waker` docs are the normative API here.

---

## 1. Why This Matters

Thread-per-connection collapses long before the machine does: each idle thread still costs stack memory and scheduler time, and a thousand mostly-idle sockets waste a thousand stacks. Production runtimes (Tokio, async-std, Go's netpoller) invert this: **one thread drives thousands of sockets**, each registered with the kernel, waking only when ready. This lesson builds that machine from std primitives only: a reactor modelling readiness, a timer wheel driving a logical clock, a cooperative executor polling Rust `Future`s, and a real non-blocking TCP echo server on `127.0.0.1` ephemeral ports.

**Portability note (read first):** real `epoll`/`kqueue` bindings need libc and are platform-specific. To stay std-only and cross-platform (this repo develops on macOS), the `Reactor` below is a *deterministic in-process reactor over abstract readiness sources*: you feed it readiness with `set_ready`, and it applies exactly the level- vs edge-triggered rules the kernel applies. The echo server, by contrast, uses real OS sockets via `TcpListener::set_nonblocking` + `WouldBlock` polling — no epoll/kqueue dependency, no Linux-only APIs.

---

## 2. Core Mental Model

### 2.1 Reactor: level-triggered vs edge-triggered

```text
source becomes ready ──► reactor.poll_ready()
  Level: returns the source on EVERY poll while it stays ready
  Edge:  returns the source only on the poll after the 0→1 transition
```

- **Level-triggered** (default for `poll`/`kqueue`): safe to poll lazily; you will be told again. Forgetting one ready source is forgiven on the next poll.
- **Edge-triggered** (default for `epoll`): you get exactly one notification per transition, so you *must* drain the source completely (read until `WouldBlock`) or you may never be told again. Re-arming requires a new 0→1 transition.

`Reactor::poll_ready` returns source ids sorted ascending. Edge mode remembers the previous ready set; unregistering a source also clears its ready/previous state.

### 2.2 Timer wheel + logical clock

A timer wheel hashes each deadline into one of `slots` buckets (`deadline % slots`); advancing the clock scans buckets and fires everything due, ordered by `(deadline, insertion sequence)` — ties keep FIFO order. This lesson's wheel is *logical*: time moves only when `advance(delta)` is called. That makes timing tests exact (no `sleep` flakiness) and lets an executor *jump* straight to the next deadline instead of busy-waiting.

### 2.3 Cooperative executor: poll, park, jump

```text
ready queue ──poll──► Ready ──► drop task, count it
                └──► Pending ──► requeue (round-robin)
round with no Ready and no wake():
   sleeper registered? ──yes──► logical clock jumps to earliest deadline, wake sleepers
                      └──no──► deadlock: stop, pending tasks remain (never spin forever)
```

Futures never preempt each other: a task runs until it returns `Pending`. `YieldNow` returns `Pending` once (calling `wake_by_ref`) and `Ready` on the next poll, so sibling tasks interleave fairly. `SleepFuture` (from `ClockHandle::sleep`) registers its waker with the shared clock; the executor advances the clock and wakes it when due. `block_on` is the degenerate one-task runtime: poll, and `park()` the thread until the waker unparks it.

### 2.4 Non-blocking echo server

```text
TcpListener(set_nonblocking) ──accept──► TcpStream(set_nonblocking)
   WouldBlock on accept/read/write  = "not yet", never fatal
   Ok(0) on read                    = peer half-closed: flush output, then close
   partial write                    = keep the remainder buffered per connection
   idle >= idle_timeout_ms          = drop connection, count timed_out
```

The server accepts up to `max_connections`, then serves those sockets until every one closes or times out, returning `EchoStats`. Partial writes are the classic bug: `write` may accept fewer bytes than offered, so each connection carries an output buffer with a drain cursor. `idle_timeout_ms == 0` disables the idle timeout.

Edge cases: `max_connections == 0` returns default stats immediately; zero-length reads are EOF, not errors; deadlines already in the past make `sleep_until` immediately ready.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 03-03
```

Open `work/03-03/src/lib.rs` and implement this exact public API (signatures are given; bodies are `todo!()`):

1. **`TriggerMode`** — `Level` / `Edge`. **`Reactor`** — `new(mode)`, `register(id) -> bool` (false if already registered), `unregister(id) -> bool`, `set_ready(id, ready) -> bool` (false if unregistered), `is_registered(id)`, `len()`, `is_empty()`, `poll_ready(&mut self) -> Vec<usize>` (sorted; edge mode reports only sources whose readiness rose since the last poll).
2. **`TimerWheel`** — `new(slots)` (`0` treated as 1), `schedule(delay_ms, id)`, `advance(delta_ms) -> Vec<u64>` (ids due, ordered by deadline then insertion order), `cancel(id) -> bool` (cancels the earliest-scheduled pending entry with that id), `contains(id)`, `next_deadline()`, `now_ms()`, `len()`, `is_empty()`.
3. **`ClockHandle`** (cloneable) — `now_ms()`, `sleep(delay_ms) -> SleepFuture`, `sleep_until(deadline_ms) -> SleepFuture`; **`SleepFuture`** implements `Future<Output = ()>`, ready once the logical clock reaches its deadline (past deadlines are ready immediately).
4. **`YieldNow`** — `new()`, implements `Future<Output = ()>`: first poll pends after `wake_by_ref`, second poll is ready. Plus the `yield_now()` constructor.
5. **`Executor`** — `new()`, `clock() -> ClockHandle`, `spawn(fut)` for `F: Future<Output = ()> + Send + 'static`, `pending_tasks()`, `now_ms()`, `run() -> usize` (number of tasks completed this run; round-robin polling, logical-clock jumps to the next sleeper when no task progresses, stops instead of spinning if a pending task has no timer source).
6. **`block_on(fut) -> F::Output`** — poll/park loop driven by a thread-unparking `Waker`.
7. **`run_echo_server(listener, EchoConfig) -> io::Result<EchoStats>`** — non-blocking echo as in §2.4. `EchoConfig { max_connections, idle_timeout_ms }`, `EchoStats { accepted, echoed_bytes, timed_out, closed }` (derive `Debug, Default, Clone, Copy, PartialEq, Eq` on stats).

Constraints: safe Rust only, std only, tests bind `127.0.0.1:0` only, no login to wall-clock timing in the executor/reactor paths (logical clock); the echo server's idle timeout is real elapsed time.

Run the tests:

```bash
./learn test 03-03
```

---

## 4. Further Reading

- Rust std docs: `std::future::Future`, `std::task::{Poll, Waker, Wake}` — the contract your executor implements.
- Stevens, *UNIX Network Programming*, Vol. 1, Ch. 6 — level vs edge triggering, `poll`/`epoll` semantics.
- Tokio tutorial (tokio.rs) — reactor/executor split in a production runtime.
- Linux `epoll(7)` man page — edge-triggered drain rules (read-only; you do not call it here).
