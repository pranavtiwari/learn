# Lesson 12-01: Lock-Free SPSC Ring Buffer & False-Sharing Benchmarks

**Track:** `12-hardware-gpu` | **Difficulty:** L3 (Systems Engineer) | **Language:** Rust | **Est. Time:** 90 min  
**Prerequisite:** 03-04

> Reference: `03-04` ([What Every Programmer Should Know About Memory](../../../papers/what-every-programmer-should-know-about-memory.md), [Latency Numbers](../../../guides/latency-numbers.md)); Rust std `std::sync::atomic` docs.

---

## 1. Why This Matters

A lock-free single-producer, single-consumer (SPSC) ring buffer sits on the critical path of audio engines, kernel/NIC ring queues (like `io_uring`), telemetry collectors, and low-latency trading pipelines. You might assume that avoiding a mutex automatically gives linear multi-core speed—yet naive lock-free rings often run *slower* than a mutex under contention because of two hardware-level traps.

The first trap is **false sharing**. CPUs transfer coherence ownership in 64-byte cache lines, not individual 8-byte words. If the producer's `tail` index and the consumer's `head` index sit in the same 64-byte cache line, every store by the producer invalidates the consumer's copy under the MESI coherence protocol (and vice versa), bouncing the cache line back and forth across cores even though the two threads never write the same field.

The second trap is **broken memory ordering**. Publishing `tail` with `Relaxed` ordering before the slot payload is visible in memory—or reusing a ring slot before the consumer's read completes—creates silent, load-dependent data corruption. This lesson turns both hardware realities into deterministic, testable invariants: cache-line separation is verified by byte addresses, and correctness is verified across threads via exact FIFO and conservation laws without relying on flaky wall-clock assertions.

---

## 2. Core Mental Model

### 2.1 Monotonic Head and Tail Indices

Instead of wrapping `head` and `tail` modulo `capacity` inside the atomic counters, store ever-increasing `usize` indices and mask only when indexing the backing slot slice (`index & mask`, requiring a power-of-two capacity `>= 2`):

- **Empty:** `tail == head` (`tail.wrapping_sub(head) == 0`).
- **Full:** `tail.wrapping_sub(head) == capacity`. All `capacity` slots are usable—no sentinel wasted slot is needed.
- **Slot address:** `slots[index & (capacity - 1)]`.

```text
producer (Core 0)                    consumer (Core 1)
  | write slots[cached_tail & mask]    | read slots[cached_head & mask]
  | cached_tail += 1                   | cached_head += 1
  v tail.store(cached_tail, Release)   v head.store(cached_head, Release)
─────────────────────────────────────────────────────────────────────────
Acquire/Release happens-before:
  - Consumer Acquire-loads `tail` before reading slot -> sees producer's write.
  - Producer Acquire-loads `head` before overwriting slot -> consumer done reading.
```

### 2.2 Memory Ordering Pairing (Acquire / Release)

Each handoff is a one-way publication between two threads, which maps directly to `Ordering::Release` on store and `Ordering::Acquire` on load—never `SeqCst` overhead, and never `Relaxed` on shared slot publication:

```text
Producer: write slot[idx]  ──► tail.store(new_tail, Release)
                                      │ synchronizes-with
Consumer: tail.load(Acquire) ◄────────┘
              └──► safe to read slot[idx]
```

Symmetrically, the consumer's `head.store(new_head, Release)` guarantees its read of `slots[idx]` happens-before the producer's `head.load(Acquire)` authorizes overwriting `slots[idx]`.

### 2.3 False Sharing & Cache-Line Padding

Placing two `AtomicUsize` fields side by side in `#[repr(C)]` packs them 8 bytes apart on a single 64-byte line. Wrapping each atomic in `#[repr(align(64))]` with padding (`PaddedAtomicUsize`) forces at least 64 bytes of separation so each index lives on an independent cache line:

```text
UnpaddedCounters: [ a (8B) | b (8B) | ... same 64B cache line ... ] -> MESI ping-pong
PaddedCounters:   [ a (8B) + 56B pad ][ b (8B) + 56B pad ]          -> independent lines
SpscRing:         head on line H, tail on line T (abs_diff >= 64)
```

### 2.4 Cached Local Shadows

Even with padded lines, reading the remote thread's atomic index on every push or pop generates unnecessary shared-cache traffic. Each handle caches its own index plus its last-observed copy of the peer's index:

- `Producer` stores `cached_tail` and `cached_head`. It reloads `ring.head.load()` (Acquire) **only** when `cached_tail.wrapping_sub(cached_head) >= capacity`.
- `Consumer` stores `cached_head` and `cached_tail`. It reloads `ring.tail.load()` (Acquire) **only** when `cached_head == cached_tail`.

Between refreshes, neither thread reads the other thread's cache line at all.

### Failure Modes & Edge Cases

- **Invalid capacities:** `SpscRing::new(capacity)` and `spsc_channel(capacity)` must panic for `0`, `1`, or any non-power-of-two (`3`, `6`, `12`, ...).
- **Full / empty behavior:** `try_push(value)` when full returns `Err(value)` unchanged without mutating `tail`; `try_pop()` when empty returns `None` without mutating `head`.
- **Drop safety for non-`Copy` types:** If `SpscRing<T>` is dropped while items remain between `head` and `tail` (e.g., `String`), `Drop` must invoke `assume_init_drop()` on each initialized slot exactly once, and never drop uninitialized or already-popped slots.
- **No `SeqCst` and no wall-clock grading:** `hammer_counters(padded, increments)` must preserve exact counts `(increments, increments)` using `fetch_add`; tests verify layout via `addr_of!` byte distances and `same_cache_line`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 12-01
```

Open `work/12-01/src/lib.rs` (crate `spsc_lab`, Rust stdlib only, safe public API with `unsafe` confined to slot reads/writes/drops and `Send`/`Sync` impls) and implement:

```rust
pub const CACHE_LINE_BYTES: usize = 64;

#[repr(align(64))]
pub struct PaddedAtomicUsize { /* ... */ }
impl PaddedAtomicUsize {
    pub fn new(value: usize) -> Self
    pub fn load(&self) -> usize                   // Ordering::Acquire
    pub fn store(&self, value: usize)             // Ordering::Release
    pub fn fetch_add(&self, value: usize) -> usize // Ordering::AcqRel
}

#[repr(C)] pub struct UnpaddedCounters { pub a: AtomicUsize, pub b: AtomicUsize }
impl UnpaddedCounters {
    pub fn new() -> Self
    pub fn inc_a(&self) -> usize; pub fn inc_b(&self) -> usize
    pub fn get_a(&self) -> usize; pub fn get_b(&self) -> usize
}

#[repr(C)] pub struct PaddedCounters { pub a: PaddedAtomicUsize, pub b: PaddedAtomicUsize }
impl PaddedCounters {
    pub fn new() -> Self
    pub fn inc_a(&self) -> usize; pub fn inc_b(&self) -> usize
    pub fn get_a(&self) -> usize; pub fn get_b(&self) -> usize
}

pub fn cache_line_index(address: usize) -> usize
pub fn same_cache_line(a: usize, b: usize) -> bool
pub fn unpadded_counter_distance() -> usize
pub fn padded_counter_distance() -> usize
pub fn hammer_counters(padded: bool, increments: u64) -> (u64, u64)

impl<T> SpscRing<T> {
    pub fn new(capacity: usize) -> Self
    pub fn capacity(&self) -> usize
    pub fn len(&self) -> usize
    pub fn is_empty(&self) -> bool
    pub fn is_full(&self) -> bool
    pub fn head_index(&self) -> usize
    pub fn tail_index(&self) -> usize
    pub fn head_tail_distance_bytes(&self) -> usize
}
impl<T> Producer<T> {
    pub fn try_push(&mut self, value: T) -> Result<(), T>
    pub fn capacity(&self) -> usize
    pub fn cached_tail(&self) -> usize
    pub fn cached_head(&self) -> usize
    pub fn ring(&self) -> &SpscRing<T>
}
impl<T> Consumer<T> {
    pub fn try_pop(&mut self) -> Option<T>
    pub fn capacity(&self) -> usize
    pub fn cached_head(&self) -> usize
    pub fn cached_tail(&self) -> usize
    pub fn ring(&self) -> &SpscRing<T>
}
pub fn spsc_channel<T>(capacity: usize) -> (Producer<T>, Consumer<T>)
pub fn run_spsc_transfer(capacity: usize, n: u64) -> (u64, u128)
```

Run the automated test suite:

```bash
./learn test 12-01
./learn test 12-01 --solution
```

---

## 4. Further Reading

- Ulrich Drepper, *What Every Programmer Should Know About Memory* — [papers/what-every-programmer-should-know-about-memory.md](../../../papers/what-every-programmer-should-know-about-memory.md).
- Latency Numbers Every Programmer Should Know — [guides/latency-numbers.md](../../../guides/latency-numbers.md).
- Russ Cox, "Cache-Line False Sharing" (`go.dev` notes) and Martin Thompson, *Mechanical Sympathy: Single-Writer Principle & SPSC Ring Buffers*.
- Rust Standard Library Documentation: `std::sync::atomic::Ordering` and `std::mem::MaybeUninit`.
