# Hints for 12-01: Lock-Free SPSC Ring Buffer & False-Sharing Benchmarks

## Level 1 — Monotonic indices, padded lines
Use ever-increasing head/tail counters (never masked atomics): full iff `tail - head == capacity`, empty iff equal, slot is `index & mask`. Put `head` and `tail` in separate `#[repr(align(64))]` wrappers so their addresses differ by at least 64 bytes and never share a line. Each handle keeps local shadows (`cached_tail`/`cached_head` on the producer, mirrored on the consumer) and only touches the shared atomics to publish its own index or when its shadow says full/empty.

## Level 2 — Publication order is the whole protocol
Producer: if the cached shadow says full, Acquire-load `head` once and re-check; if still full return `Err(value)`. Otherwise write the slot, bump the cached tail, then Release-store it. Consumer: if the cached shadow says empty, Acquire-load `tail` once; if still equal return `None`. Otherwise read the slot out, bump cached head, then Release-store it. Never SeqCst; never publish the index before the slot write. Capacity must be a power of two >= 2 — assert it in `new`.

## Level 3 — Shadows, wrap-around, and distance checks
Wrap-around is free with monotonic indices: after millions of pushes `index & mask` cycles the slots while `tail - head` stays exact (use wrapping arithmetic to be safe). `len()`/distance helpers are plain Acquire loads and address arithmetic (`addr_of!` diff) — tests assert `padded_counter_distance() >= 64`, `unpadded_counter_distance() < 64`, and `ring.head_tail_distance_bytes() >= 64` plus `!same_cache_line(head_addr, tail_addr)` indirectly via the ring helper. `hammer_counters` must return exact totals `(increments, increments)`; if a count is lost you lost a fetch_add, not a race to tune. Pitfall: reloading the remote index on every operation defeats the shadow caching and the cached_* accessors in tests will expose it.
