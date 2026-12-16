//! Lock-free SPSC ring buffer with cache-line-padded head/tail indices.
//!
//! One producer thread owns `Producer`, one consumer thread owns `Consumer`.
//! Monotonic indices (never masked in the atomics) make full/empty exact:
//! `tail - head == capacity` is full, `== 0` is empty, no wasted slot.
//! The slot index is `index & mask` (capacity is a power of two).
//! Producer publishes with a Release store to `tail` after writing the slot;
//! consumer Acquire-loads `tail` before reading the slot. The symmetric
//! Release-store / Acquire-load pair on `head` protects slot reuse.
use std::cell::UnsafeCell;
use std::mem::MaybeUninit;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;

pub const CACHE_LINE_BYTES: usize = 64;

/// An `AtomicUsize` occupying its own cache line (size and alignment 64).
#[repr(align(64))]
pub struct PaddedAtomicUsize {
    inner: AtomicUsize,
    _padding: [u8; 56],
}
impl PaddedAtomicUsize {
    pub fn new(value: usize) -> Self {
        Self { inner: AtomicUsize::new(value), _padding: [0; 56] }
    }
    /// Acquire load: pairs with other threads' Release stores.
    pub fn load(&self) -> usize { self.inner.load(Ordering::Acquire) }
    /// Release store: publishes prior slot writes to the other thread.
    pub fn store(&self, value: usize) { self.inner.store(value, Ordering::Release) }
    pub fn fetch_add(&self, value: usize) -> usize { self.inner.fetch_add(value, Ordering::AcqRel) }
}
impl Default for PaddedAtomicUsize {
    fn default() -> Self { Self::new(0) }
}
impl std::fmt::Debug for PaddedAtomicUsize {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("PaddedAtomicUsize").field("value", &self.load()).finish()
    }
}

/// Two counters packed together: `a` and `b` share one cache line.
#[repr(C)]
pub struct UnpaddedCounters {
    pub a: AtomicUsize,
    pub b: AtomicUsize,
}
impl UnpaddedCounters {
    pub fn new() -> Self { Self { a: AtomicUsize::new(0), b: AtomicUsize::new(0) } }
    pub fn inc_a(&self) -> usize { self.a.fetch_add(1, Ordering::Relaxed) }
    pub fn inc_b(&self) -> usize { self.b.fetch_add(1, Ordering::Relaxed) }
    pub fn get_a(&self) -> usize { self.a.load(Ordering::Relaxed) }
    pub fn get_b(&self) -> usize { self.b.load(Ordering::Relaxed) }
}
impl Default for UnpaddedCounters {
    fn default() -> Self { Self::new() }
}

/// Two counters, each alone on its own cache line: no false sharing.
#[repr(C)]
pub struct PaddedCounters {
    pub a: PaddedAtomicUsize,
    pub b: PaddedAtomicUsize,
}
impl PaddedCounters {
    pub fn new() -> Self { Self { a: PaddedAtomicUsize::new(0), b: PaddedAtomicUsize::new(0) } }
    pub fn inc_a(&self) -> usize { self.a.fetch_add(1) }
    pub fn inc_b(&self) -> usize { self.b.fetch_add(1) }
    pub fn get_a(&self) -> usize { self.a.load() }
    pub fn get_b(&self) -> usize { self.b.load() }
}
impl Default for PaddedCounters {
    fn default() -> Self { Self::new() }
}

pub fn cache_line_index(address: usize) -> usize { address / CACHE_LINE_BYTES }
pub fn same_cache_line(a: usize, b: usize) -> bool {
    cache_line_index(a) == cache_line_index(b)
}

/// Byte distance between fields `a` and `b` of a fresh `UnpaddedCounters` (< 64).
pub fn unpadded_counter_distance() -> usize {
    let c = UnpaddedCounters::new();
    let a = std::ptr::addr_of!(c.a) as usize;
    let b = std::ptr::addr_of!(c.b) as usize;
    b.abs_diff(a)
}

/// Byte distance between fields `a` and `b` of a fresh `PaddedCounters` (>= 64).
pub fn padded_counter_distance() -> usize {
    let c = PaddedCounters::new();
    let a = std::ptr::addr_of!(c.a) as usize;
    let b = std::ptr::addr_of!(c.b) as usize;
    b.abs_diff(a)
}

/// Two threads hammer counters `a` and `b` respectively, `increments` times
/// each. Returns the final `(a, b)` totals — deterministic conservation, no
/// wall-clock assertion (the padded variant is the one to benchmark by hand).
pub fn hammer_counters(padded: bool, increments: u64) -> (u64, u64) {
    if padded {
        let counters = Arc::new(PaddedCounters::new());
        let c1 = Arc::clone(&counters);
        let t1 = std::thread::spawn(move || {
            for _ in 0..increments { c1.inc_a(); }
        });
        let c2 = Arc::clone(&counters);
        let t2 = std::thread::spawn(move || {
            for _ in 0..increments { c2.inc_b(); }
        });
        t1.join().unwrap();
        t2.join().unwrap();
        (counters.get_a() as u64, counters.get_b() as u64)
    } else {
        let counters = Arc::new(UnpaddedCounters::new());
        let c1 = Arc::clone(&counters);
        let t1 = std::thread::spawn(move || {
            for _ in 0..increments { c1.inc_a(); }
        });
        let c2 = Arc::clone(&counters);
        let t2 = std::thread::spawn(move || {
            for _ in 0..increments { c2.inc_b(); }
        });
        t1.join().unwrap();
        t2.join().unwrap();
        (counters.get_a() as u64, counters.get_b() as u64)
    }
}

pub struct SpscRing<T> {
    slots: Box<[UnsafeCell<MaybeUninit<T>>]>,
    capacity: usize,
    mask: usize,
    head: PaddedAtomicUsize,
    tail: PaddedAtomicUsize,
}

impl<T> SpscRing<T> {
    /// Panics unless `capacity` is a power of two >= 2.
    pub fn new(capacity: usize) -> Self {
        assert!(
            capacity >= 2 && capacity.is_power_of_two(),
            "SpscRing capacity must be a power of two >= 2, got {capacity}"
        );
        let mut slots = Vec::with_capacity(capacity);
        for _ in 0..capacity {
            slots.push(UnsafeCell::new(MaybeUninit::uninit()));
        }
        Self {
            slots: slots.into_boxed_slice(),
            capacity,
            mask: capacity - 1,
            head: PaddedAtomicUsize::new(0),
            tail: PaddedAtomicUsize::new(0),
        }
    }
    pub fn capacity(&self) -> usize { self.capacity }
    /// Snapshot `tail - head` (Acquire loads). Exact when quiescent.
    pub fn len(&self) -> usize { self.tail.load().wrapping_sub(self.head.load()) }
    pub fn is_empty(&self) -> bool { self.len() == 0 }
    pub fn is_full(&self) -> bool { self.len() == self.capacity }
    pub fn head_index(&self) -> usize { self.head.load() }
    pub fn tail_index(&self) -> usize { self.tail.load() }
    /// Byte distance between head and tail storage; >= 64 by padding, so the
    /// two hot indices never share a cache line.
    pub fn head_tail_distance_bytes(&self) -> usize {
        let h = std::ptr::addr_of!(self.head) as usize;
        let t = std::ptr::addr_of!(self.tail) as usize;
        h.abs_diff(t)
    }
}

// SAFETY: the SPSC protocol (one Producer, one Consumer) guarantees at most
// one thread writes a slot while the other reads it, and the Acquire/Release
// pairs on head/tail order those accesses. Sharing is only sound through
// the split Producer/Consumer handles; both handle types are Send where T: Send.
unsafe impl<T: Send> Send for SpscRing<T> {}
unsafe impl<T: Send> Sync for SpscRing<T> {}

impl<T> Drop for SpscRing<T> {
    fn drop(&mut self) {
        let head = *self.head.inner.get_mut();
        let tail = *self.tail.inner.get_mut();
        let mut i = head;
        while i != tail {
            let slot = self.slots[i & self.mask].get();
            unsafe {
                (*slot).assume_init_drop();
            }
            i = i.wrapping_add(1);
        }
    }
}
impl<T> std::fmt::Debug for SpscRing<T> {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("SpscRing")
            .field("capacity", &self.capacity)
            .field("head", &self.head_index())
            .field("tail", &self.tail_index())
            .finish()
    }
}

pub struct Producer<T> {
    ring: Arc<SpscRing<T>>,
    cached_tail: usize,
    cached_head: usize,
}
impl<T> Producer<T> {
    /// Non-blocking push. Returns `Err(value)` unchanged when the ring is full.
    /// Only reloads the shared head when the cached shadow says "full".
    pub fn try_push(&mut self, value: T) -> Result<(), T> {
        if self.cached_tail.wrapping_sub(self.cached_head) >= self.ring.capacity {
            self.cached_head = self.ring.head.load();
            if self.cached_tail.wrapping_sub(self.cached_head) >= self.ring.capacity {
                return Err(value);
            }
        }
        let idx = self.cached_tail & self.ring.mask;
        // SAFETY: slot is free (tail-head < capacity) and only the producer writes it.
        unsafe {
            std::ptr::write(self.ring.slots[idx].get(), MaybeUninit::new(value));
        }
        self.cached_tail = self.cached_tail.wrapping_add(1);
        // Release: slot write becomes visible before tail advances.
        self.ring.tail.store(self.cached_tail);
        Ok(())
    }
    pub fn capacity(&self) -> usize { self.ring.capacity }
    pub fn cached_tail(&self) -> usize { self.cached_tail }
    pub fn cached_head(&self) -> usize { self.cached_head }
    pub fn ring(&self) -> &SpscRing<T> { &self.ring }
}

pub struct Consumer<T> {
    ring: Arc<SpscRing<T>>,
    cached_head: usize,
    cached_tail: usize,
}
impl<T> Consumer<T> {
    /// Non-blocking pop. `None` when empty at the last Acquire reload of tail.
    pub fn try_pop(&mut self) -> Option<T> {
        if self.cached_head == self.cached_tail {
            self.cached_tail = self.ring.tail.load();
            if self.cached_head == self.cached_tail {
                return None;
            }
        }
        let idx = self.cached_head & self.ring.mask;
        // SAFETY: slot holds a published item (head < tail seen via Acquire);
        // only the consumer reads it; we take ownership exactly once.
        let value = unsafe { (*self.ring.slots[idx].get()).assume_init_read() };
        self.cached_head = self.cached_head.wrapping_add(1);
        // Release: slot is free for reuse only after we finished reading it.
        self.ring.head.store(self.cached_head);
        Some(value)
    }
    pub fn capacity(&self) -> usize { self.ring.capacity }
    pub fn cached_head(&self) -> usize { self.cached_head }
    pub fn cached_tail(&self) -> usize { self.cached_tail }
    pub fn ring(&self) -> &SpscRing<T> { &self.ring }
}

pub fn spsc_channel<T>(capacity: usize) -> (Producer<T>, Consumer<T>) {
    let ring = Arc::new(SpscRing::new(capacity));
    (
        Producer { ring: Arc::clone(&ring), cached_tail: 0, cached_head: 0 },
        Consumer { ring, cached_head: 0, cached_tail: 0 },
    )
}

/// Runs a producer thread sending `0..n` through a ring of `capacity` while
/// the calling thread consumes. Returns `(count_received, sum_received)`;
/// both are exact (sum = n*(n-1)/2) regardless of scheduling.
pub fn run_spsc_transfer(capacity: usize, n: u64) -> (u64, u128) {
    let (mut producer, mut consumer) = spsc_channel::<u64>(capacity);
    let handle = std::thread::spawn(move || {
        let mut value = 0u64;
        while value < n {
            match producer.try_push(value) {
                Ok(()) => value += 1,
                Err(_) => std::thread::yield_now(),
            }
        }
        producer
    });
    let mut count: u64 = 0;
    let mut sum: u128 = 0;
    while count < n {
        match consumer.try_pop() {
            Some(v) => {
                count += 1;
                sum += v as u128;
            }
            None => std::thread::yield_now(),
        }
    }
    let _producer = handle.join().unwrap();
    (count, sum)
}
