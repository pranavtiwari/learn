# Hints for 03-03: Event Loops, Non-Blocking I/O & Async Runtimes

## Level 1 — Separate readiness, timers, and scheduling
Three independent machines: `Reactor` only tracks which ids are ready (level: report all; edge: report a `difference` against the previous ready set, then replace previous := current). `TimerWheel` only tracks deadlines on a logical clock that moves in `advance`. `Executor` owns tasks plus a shared clock; `SleepFuture` registers a waker there. Keeping the clock logical means the executor never sleeps in real time — when no task progresses it jumps `now` to the earliest sleeper deadline and wakes those sleepers.

## Level 2 — Poll rounds, wake counting, and the deadlock exit
Pop each queued task once per round, poll, requeue if pending. Progress in a round = a task completed OR the counting waker's counter moved (that's how `YieldNow`, which pends once after `wake_by_ref`, eventually completes). If a whole round makes no progress: if sleepers exist, jump the clock to the minimum deadline, wake those wakers, continue. If no sleeper exists, break and return the completed count — spinning would hang the test suite forever on a never-ready future.
For the wheel: store `(deadline, seq, id)` in bucket `deadline % slots`; `advance` partitions every bucket into due/kept, sorts due by `(deadline, seq)`, returns ids. `cancel` removes the matching entry with the smallest `seq`.

## Level 3 — Blocking sockets without blocking, and partial writes
Echo server loop: listener `set_nonblocking(true)`; accept until `WouldBlock`; per connection read into a buffer — `Ok(0)` means EOF (flush pending output, then close and count `closed`), `Ok(n)` appends to that connection's output buffer and updates `last_activity`, `WouldBlock` means try again next loop after a 1ms sleep. Writes may be partial (`Ok(n) < offered`): keep `out_pos` cursor, compact only when fully drained. Idle check uses `Instant` elapsed vs `idle_timeout_ms` (0 disables). Terminate when `accepted == max_connections && conns.is_empty()` (and `max_connections == 0` returns default stats at once).
Pitfall: `block_on` must park on the *current thread* (`std::thread::current()` inside the `Wake`), and a `wake_by_ref` during the first poll must still make progress — std's park token handles wake-before-park if you use `park()` directly.
