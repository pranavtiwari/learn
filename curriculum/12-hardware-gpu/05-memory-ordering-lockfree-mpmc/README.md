# Lesson 12-05: Memory Ordering, Atomic State Machines & Lock-Free MPMC Queues

**Track:** `12-hardware-gpu` | **Difficulty:** L4 (Staff / Principal) | **Language:** Rust | **Est. Time:** 105 min

> Reference: `12-01` (SPSC ring buffers & Acquire/Release); Dmitry Vyukov, *Bounded MPMC Queue*; C++11 / Rust `std::sync::atomic` memory model.

---

## 1. Why This Matters

An SPSC ring buffer (`12-01`) works with two monotonically increasing indices because only one thread ever writes `tail` and only one thread ever writes `head`. The moment **multiple producers** and **multiple consumers** share a bounded ring, two subtle concurrency hazards break naive index-based designs:

1. **Torn claims & lost publication:** Two producers can no longer write a slot first and bump `tail` afterward—both would overwrite the same slot. If they claim a slot index *first* with a CAS (`compare_exchange`) and write the payload *second*, a consumer observing `tail` advance would read uninitialized `MaybeUninit<T>` memory before the winning producer finished writing!
2. **The ABA problem:** If a slot state only tracks "empty vs. full" (a 1-bit flag) or a wrapped buffer index `pos % capacity`, a stalled producer or consumer can wake up after a full wrap-around cycle, observe the same slot value it saw earlier, and corrupt an active slot.

Dmitry Vyukov's bounded MPMC queue solves both with an elegant **per-slot monotonic sequence state machine**. Understanding why it works without a single `SeqCst` fence requires separating *atomicity* (indivisibility of one read-modify-write) from *memory ordering* (`Relaxed`, `Acquire`, `Release`, `SeqCst`), which governs cross-thread visibility and instruction reordering by both the compiler and CPU store buffers.

---

## 2. Core Mental Model

### 2.1 Memory Orderings: Atomicity vs. Visibility

- **`Relaxed`:** Guarantees atomicity and a per-variable modification order, **but zero cross-variable happens-before ordering**. Ideal for reading a speculative `enqueue_pos` / `dequeue_pos` cursor or claiming a ticket via CAS before verifying slot ownership via `sequence`.
- **`Release` (stores):** Guarantees that all prior non-atomic and atomic writes in this thread (such as writing `MaybeUninit<T>` into a slot) cannot be reordered *after* this store. Publishes payload state to any thread that subsequently reads the same atomic with `Acquire`.
- **`Acquire` (loads):** Guarantees that all subsequent reads/writes in this thread (such as reading `MaybeUninit<T>` from a slot) cannot be reordered *before* this load. Pairs with a `Release` store on the **same atomic variable** to establish a formal *happens-before* edge.
- **`SeqCst`:** Adds a single global total order across all `SeqCst` operations in the program, emitting heavyweight barriers (`MFENCE`/`DMB`) on weak or TSO hardware. Vyukov's MPMC queue needs **no `SeqCst` anywhere** because every slot handoff is a point-to-point `Release` → `Acquire` synchronization on `slot.sequence`.

### 2.2 Vyukov Per-Slot Sequence State Machine

For a power-of-two capacity $C$ (`mask = C - 1`), slot $i$ begins with `sequence = i`. Each slot steps monotonically through cycles separated by $C$:

```text
Initial (slot i):  sequence == i
  |
  |  Producer claims pos (where pos & mask == i):
  |    1. seq = slot.sequence.load(Acquire)
  |    2. diff = seq.wrapping_sub(pos) as isize
  |       - diff == 0 : slot is FREE for this cycle -> CAS(enqueue_pos, pos -> pos + 1, Relaxed)
  |       - diff <  0 : queue is FULL (consumer has not freed previous cycle) -> return Err(value)
  |       - diff >  0 : another producer already claimed pos -> reload enqueue_pos & retry
  |    3. unsafe { (*slot.data.get()).write(value); }
  |    4. slot.sequence.store(pos + 1, Release)   <-- publishes value to consumers
  v
Filled (slot i):   sequence == pos + 1
  |
  |  Consumer claims pos (where pos & mask == i):
  |    1. seq = slot.sequence.load(Acquire)
  |    2. diff = seq.wrapping_sub(pos + 1) as isize
  |       - diff == 0 : slot is FILLED for this cycle -> CAS(dequeue_pos, pos -> pos + 1, Relaxed)
  |       - diff <  0 : queue is EMPTY (producer has not published yet) -> return None
  |       - diff >  0 : another consumer already claimed pos -> reload dequeue_pos & retry
  |    3. let val = unsafe { (*slot.data.get()).assume_init_read() };
  |    4. slot.sequence.store(pos + mask + 1, Release)  <-- frees slot for next cycle (pos + C)
  v
Next cycle free:   sequence == pos + C
```

Because `sequence` increases monotonically (`i`, `i + 1`, `i + C`, `i + C + 1`, ...), two threads at different cycles never see the same `sequence` value, completely eliminating ABA hazards while permitting concurrent progress across different slots.

### 2.3 Failure Modes & Edge Cases

- **Invalid capacities:** `Queue::new(capacity)` must return `None` whenever `capacity < 2` or `!capacity.is_power_of_two()` (e.g., `0`, `1`, `3`, `6`). Bitmask indexing `pos & mask` is only valid for powers of two, and `capacity >= 2` avoids degenerate single-slot wrap assumptions.
- **Full / empty ownership:** On full, `try_push(value)` must return `Err(value)` without dropping or leaking `value`. On empty, `try_pop()` returns `None`.
- **Stalled producer between CAS and `Release`:** If producer A wins the CAS on `enqueue_pos` (`pos = 5`) and pauses before storing `sequence = 6`, producer B at `pos = 6` sees `slot[6].sequence == 6` (`diff == 0`) and proceeds independently, while consumer C at `dequeue_pos = 5` sees `slot[5].sequence == 5` (`diff = 5 - 6 = -1 < 0`) and safely observes `None` (empty) instead of reading uninitialized memory!
- **Signed wrap-around arithmetic:** Always compute `diff = seq.wrapping_sub(expected) as isize` rather than comparing `seq < expected`, so wrap-around remains well-defined.
- **Drop cleanup & `Send`/`Sync` bounds:** `Queue<T>` implements `Drop` by draining remaining elements (`while self.try_pop().is_some() {}`) so non-`Copy` items are never leaked and `MaybeUninit<T>` is never double-dropped. `Send` and `Sync` are sound only when `T: Send` because ownership of `T` moves across threads.
- **Approximate length:** `len_approx()` loads `enqueue_pos` and `dequeue_pos` with `Relaxed` ordering and returns `e.saturating_sub(d).min(self.capacity())`—useful for diagnostics, never for synchronization.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 12-05
```

Open `work/12-05/src/lib.rs` and implement the exact public API (zero external dependencies; `std` only):

1. **`Queue<T>` Construction & Metadata:**
   - `pub fn new(capacity: usize) -> Option<Self>` — validate `capacity >= 2 && capacity.is_power_of_two()`, initialize `buffer[i].sequence = i`, `enqueue_pos = 0`, `dequeue_pos = 0`.
   - `pub fn capacity(&self) -> usize`
   - `pub fn len_approx(&self) -> usize` and `pub fn is_empty_approx(&self) -> bool`
2. **Lock-Free Non-Blocking Operations:**
   - `pub fn try_push(&self, value: T) -> Result<(), T>` — Vyukov producer CAS loop, `UnsafeCell<MaybeUninit<T>>` write, `Release` store `pos + 1`.
   - `pub fn try_pop(&self) -> Option<T>` — Vyukov consumer CAS loop, `Acquire`-paired `assume_init_read()`, `Release` store `pos + mask + 1`.
3. **Safety & Cleanup:**
   - `unsafe impl<T: Send> Send for Queue<T>` and `unsafe impl<T: Send> Sync for Queue<T>`.
   - `impl<T> Drop for Queue<T>` — drain all remaining initialized slots exactly once.

Run the automated multi-producer/multi-consumer test suite:

```bash
./learn test 12-05
```

---

## 4. Further Reading

- Dmitry Vyukov, *"Bounded MPMC Queue"* (1024cores.net) — the canonical per-slot sequence-stamp design.
- Mara Bos, *Rust Atomics and Locks* (O'Reilly, 2023), Ch. 3 ("Memory Ordering") & Ch. 9 ("Building Our Own Locks / Channels") — formal Rust `Acquire`/`Release` happens-before rules.
- Herb Sutter, *"atomic<> Weapons"* (CppCon / C++ and Beyond 2012) — hardware store buffers, reordering, and why `SeqCst` differs from `Acquire`/`Release`.
- Maurice Herlihy & Nir Shavit, *The Art of Multiprocessor Programming*, Ch. 10 — concurrent queues and the ABA problem.
