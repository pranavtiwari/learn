//! Bounded lock-free MPMC queue after Dmitry Vyukov's sequence-slot design.
//!
//! Each slot carries a monotonically increasing per-slot sequence stamp.
//! A producer claims slot `pos & mask` only when its stamp equals `pos`
//! (free at exactly this cycle), publishes the payload, then stamps
//! `pos + 1` with `Release`. A consumer claims the slot only when its
//! stamp equals `pos + 1` (filled), reads the payload, then stamps
//! `pos + mask + 1` with `Release`, freeing the slot for its next cycle.
//! Because stamps never repeat (mod 2^64 unreachable here), there is no ABA
//! hazard: a stale view of a slot can never look like the current cycle.

use std::cell::UnsafeCell;
use std::mem::MaybeUninit;
use std::sync::atomic::{AtomicUsize, Ordering};

struct Slot<T> {
    sequence: AtomicUsize,
    data: UnsafeCell<MaybeUninit<T>>,
}

// Safety (trait impls below): the sequence protocol guarantees exactly one
// producer writes a slot and exactly one consumer reads it per cycle, and the
// Release-store / Acquire-load pairing on `sequence` orders the payload
// access. `UnsafeCell` makes `T: !Sync` payloads sound only under this
// protocol, which is why `Sync` requires `T: Send`.
unsafe impl<T: Send> Sync for Slot<T> {}
unsafe impl<T: Send> Send for Slot<T> {}

/// Bounded MPMC queue. Capacity must be a power of two >= 2 (`new` returns
/// `None` otherwise). All operations are non-blocking (`try_*`); callers spin.
pub struct Queue<T> {
    buffer: Box<[Slot<T>]>,
    mask: usize,
    enqueue_pos: AtomicUsize,
    dequeue_pos: AtomicUsize,
}

impl<T> Queue<T> {
    pub fn new(capacity: usize) -> Option<Self> {
        if capacity < 2 || !capacity.is_power_of_two() { return None; }
        let mut buffer = Vec::with_capacity(capacity);
        for i in 0..capacity {
            buffer.push(Slot { sequence: AtomicUsize::new(i), data: UnsafeCell::new(MaybeUninit::uninit()) });
        }
        Some(Queue {
            buffer: buffer.into_boxed_slice(),
            mask: capacity - 1,
            enqueue_pos: AtomicUsize::new(0),
            dequeue_pos: AtomicUsize::new(0),
        })
    }

    pub fn capacity(&self) -> usize { self.buffer.len() }

    /// Approximate length from a snapshot of both counters (racy by design:
    /// concurrent pushes/pops may make this stale the instant it is read).
    /// Saturates at capacity.
    pub fn len_approx(&self) -> usize {
        let e = self.enqueue_pos.load(Ordering::Relaxed);
        let d = self.dequeue_pos.load(Ordering::Relaxed);
        e.saturating_sub(d).min(self.capacity())
    }

    pub fn is_empty_approx(&self) -> bool { self.len_approx() == 0 }

    /// Non-blocking push. `Err(value)` returns the value when the queue is full.
    pub fn try_push(&self, value: T) -> Result<(), T> {
        let mask = self.mask;
        let mut pos = self.enqueue_pos.load(Ordering::Relaxed);
        loop {
            let node = &self.buffer[pos & mask];
            let seq = node.sequence.load(Ordering::Acquire);
            // Signed distance between the slot stamp and this cycle.
            let diff = seq.wrapping_sub(pos) as isize;
            if diff == 0 {
                if self.enqueue_pos.compare_exchange_weak(pos, pos + 1, Ordering::Relaxed, Ordering::Relaxed).is_ok() {
                    break;
                }
            } else if diff < 0 {
                return Err(value); // slot not yet consumed in this cycle: full
            } else {
                pos = self.enqueue_pos.load(Ordering::Relaxed);
            }
        }
        let node = &self.buffer[pos & mask];
        // Safety: we alone claimed this slot this cycle; no consumer can read
        // it until the Release store below.
        unsafe { (*node.data.get()).write(value); }
        node.sequence.store(pos + 1, Ordering::Release);
        Ok(())
    }

    /// Non-blocking pop. `None` when empty at the observed instant.
    pub fn try_pop(&self) -> Option<T> {
        let mask = self.mask;
        let mut pos = self.dequeue_pos.load(Ordering::Relaxed);
        loop {
            let node = &self.buffer[pos & mask];
            let seq = node.sequence.load(Ordering::Acquire);
            let diff = seq.wrapping_sub(pos + 1) as isize;
            if diff == 0 {
                if self.dequeue_pos.compare_exchange_weak(pos, pos + 1, Ordering::Relaxed, Ordering::Relaxed).is_ok() {
                    break;
                }
            } else if diff < 0 {
                return None; // producer has not filled this cycle yet: empty
            } else {
                pos = self.dequeue_pos.load(Ordering::Relaxed);
            }
        }
        let node = &self.buffer[pos & mask];
        // Safety: Acquire load above pairs with the producer's Release store,
        // so the payload write happens-before this read; we alone claimed it.
        let value = unsafe { (*node.data.get()).assume_init_read() };
        node.sequence.store(pos + mask + 1, Ordering::Release);
        Some(value)
    }
}

// Safety: slots are only accessed under the sequence protocol above; the
// queue as a whole is Send when T is Send (ownership of buffered values moves).
unsafe impl<T: Send> Send for Queue<T> {}
unsafe impl<T: Send> Sync for Queue<T> {}

impl<T> Drop for Queue<T> {
    fn drop(&mut self) {
        // Drain whatever is still queued so T values are not leaked.
        while self.try_pop().is_some() {}
    }
}
