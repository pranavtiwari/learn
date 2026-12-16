//! TODO: implement the bounded lock-free Vyukov MPMC queue.
//! See README for the per-slot sequence protocol and memory ordering invariants.
#![allow(dead_code, unused_imports)]

use std::cell::UnsafeCell;
use std::mem::MaybeUninit;
use std::sync::atomic::{AtomicUsize, Ordering};

struct Slot<T> {
    sequence: AtomicUsize,
    data: UnsafeCell<MaybeUninit<T>>,
}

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
    pub fn new(_capacity: usize) -> Option<Self> {
        todo!("implement Queue::new")
    }

    pub fn capacity(&self) -> usize {
        todo!("implement Queue::capacity")
    }

    /// Approximate length from a snapshot of both counters (racy by design:
    /// concurrent pushes/pops may make this stale the instant it is read).
    /// Saturates at capacity.
    pub fn len_approx(&self) -> usize {
        todo!("implement Queue::len_approx")
    }

    pub fn is_empty_approx(&self) -> bool {
        todo!("implement Queue::is_empty_approx")
    }

    /// Non-blocking push. `Err(value)` returns the value when the queue is full.
    pub fn try_push(&self, _value: T) -> Result<(), T> {
        todo!("implement Queue::try_push")
    }

    /// Non-blocking pop. `None` when empty at the observed instant.
    pub fn try_pop(&self) -> Option<T> {
        todo!("implement Queue::try_pop")
    }
}

unsafe impl<T: Send> Send for Queue<T> {}
unsafe impl<T: Send> Sync for Queue<T> {}

impl<T> Drop for Queue<T> {
    fn drop(&mut self) {
        todo!("implement Drop for Queue")
    }
}
