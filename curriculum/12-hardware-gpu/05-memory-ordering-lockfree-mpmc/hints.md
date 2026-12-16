# Hints for 12-05: Memory Ordering, Atomic State Machines & Lock-Free MPMC Queues

## Level 1 — Per-Slot Sequence Initialization and Capacity Rules
Return `None` from `Queue::new(capacity)` unless `capacity >= 2 && capacity.is_power_of_two()`. Allocate a `Box<[Slot<T>]>` where slot `i` starts with `sequence: AtomicUsize::new(i)` and `data: UnsafeCell::new(MaybeUninit::uninit())`, and store `mask = capacity - 1` alongside `enqueue_pos = AtomicUsize::new(0)` and `dequeue_pos = AtomicUsize::new(0)`. Each slot's `sequence` tracks its lifecycle: `pos` means free for producer cycle `pos`, `pos + 1` means filled and ready for consumer cycle `pos`, and `pos + mask + 1` resets it for the next producer cycle.

## Level 2 — The Three-Branch CAS Loop and Memory Orderings
Both `try_push` and `try_pop` follow the same three-branch structure using `diff = seq.wrapping_sub(expected) as isize`:
- In `try_push`, `expected` is `pos`:
  - `diff == 0`: try `enqueue_pos.compare_exchange_weak(pos, pos + 1, Ordering::Relaxed, Ordering::Relaxed)`. On `Ok`, you exclusively own this slot for cycle `pos`—break out, write `value` into `MaybeUninit`, and publish with `node.sequence.store(pos + 1, Ordering::Release)`.
  - `diff < 0`: the consumer for the prior cycle has not freed this slot yet, so the queue is full—return `Err(value)`.
  - `diff > 0`: another producer already claimed `pos`—reload `pos = self.enqueue_pos.load(Ordering::Relaxed)` and retry.
- In `try_pop`, `expected` is `pos + 1`:
  - `diff == 0`: try `dequeue_pos.compare_exchange_weak(pos, pos + 1, Ordering::Relaxed, Ordering::Relaxed)`. On `Ok`, break out, read the payload (`assume_init_read()`), and free the slot with `node.sequence.store(pos + mask + 1, Ordering::Release)`.
  - `diff < 0`: no producer has published cycle `pos` yet—return `None`.
  - `diff > 0`: another consumer claimed `pos`—reload `pos = self.dequeue_pos.load(Ordering::Relaxed)` and retry.

## Level 3 — Pitfalls: Acquire/Release Pairing, Drop, and `len_approx`
Always load `node.sequence` with `Ordering::Acquire` inside the loop: this pairs with the producer's `Release` store of `pos + 1` (making the payload write visible before `assume_init_read()`) and the consumer's `Release` store of `pos + mask + 1` (ensuring the old payload read completes before the next producer overwrites `data`). Never drop `MaybeUninit` manually inside `Slot`; instead, implement `Drop for Queue<T>` as `while self.try_pop().is_some() {}` so every unconsumed `T` is dropped once and empty slots are left untouched. Finally, implement `len_approx()` with `Relaxed` loads (`e.saturating_sub(d).min(self.capacity())`) because concurrent producers/consumers can temporarily observe `d > e` across separate loads.
