# Lesson 03-05: Memory Allocators & Garbage Collection

**Track:** `03-systems-os` | **Difficulty:** L3 (Systems Engineer) | **Language:** Rust | **Est. Time:** 90 min

> Reference: `../01-bits-memory-binary-serialization/README.md` (§2.2 alignment/padding) — block headers below are the same "compiler inserts an 8-byte prefix" idea, made explicit.

---

## 1. Why This Matters

Every `malloc`/`new` call is a negotiation with a free-list: find a hole big enough, carve it, remember where it starts. Every runtime with garbage collection (Java, Go, Python, JS) faces the dual problem: find the objects nobody can reach — *including cycles*, which reference counting alone can never reclaim — and recycle their memory. This lesson implements both halves over one simulated heap: a coalescing first-fit allocator, and a tri-color mark-sweep collector whose heap *is* allocator memory, so sweeping literally frees blocks back to the free list.

---

## 2. Core Mental Model

### 2.1 Block layout, splitting, coalescing

```text
block at offset S:  [ 8B header | payload ... ]      block total = align8(8 + request), min 16
alloc(size)  returns the PAYLOAD pointer (S + 8), malloc-style
free(ptr)    looks up ptr, merges with free neighbours on BOTH sides (boundary coalescing)
```

- **First-fit**: always the lowest-address free block that fits. Deterministic, and (with splitting) it reuses holes promptly — tests assert the reused offset.
- **Split** a chosen block when the remainder is at least 16 bytes (header + minimum payload); otherwise hand out the whole block and eat the difference as **internal fragmentation** (`internal_fragmentation()` counts exactly those wasted payload bytes).
- **Coalescing** on free is what defeats **external fragmentation**: two adjacent 64B holes cannot serve a 120B request until they merge into one 128B block. Without coalescing that request fails forever despite ample free bytes — a test proves both behaviours.
- Invariant at all times: `allocated_bytes + 8·num_allocations + free_bytes == capacity`. If your stats ever violate it, a block was lost or double-counted.
- Segregated size classes (slab idea): `size_class(n)` rounds a request up to the next power of two (minimum 16) — the classic way slab allocators bucket fixed-size slots. The allocator here does *not* round to size classes; the helper exists so you can see the trade-off knob real allocators turn.

Errors are values, never panics: `InvalidSize` (zero request), `OutOfMemory`, `InvalidFree(offset)` (double free, interior pointer, never allocated), `OutOfBounds` (read/write escaping the owning allocation's usable payload — including into headers and free space).

### 2.2 Tri-color marking over cyclic graphs

```text
White = not yet seen        Gray = seen, children not yet scanned      Black = fully scanned (reachable)
collect():
  1. reset every object to White
  2. push roots as Gray; pop -> Blacken, push White children as Gray   (iterative stack, no recursion)
  3. sweep: every still-White object is garbage -> free its block, drop it
```

Why cycles don't fool it: reachability is a graph traversal, not a count. A mutually-referencing pair with no root path is never painted Gray, so it is swept — reference counting would leak it forever. A reachable cycle is painted Black like everything else and survives. Self-loops and diamonds (shared child reached twice) fall out of the visited-by-color rule for free.

Conventions you must match: after `collect`, survivors are `Black` (`color_of` reports it), fresh allocations are `White`, swept ids report `UnknownObject`. `mark_count()` computes the reachable set *without* mutating colors or sweeping — a pure preview. Marking is iterative: a 5,000-deep chain must not overflow the call stack.

The GC heap is backed by the §2.1 allocator (each object occupies `8 + 8·num_fields` payload bytes in a real block), so `heap.allocator().num_allocations() == heap.len()` after any collect, and an exhausted heap recovers once garbage is swept.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 03-05
```

Open `work/03-05/src/lib.rs` and implement this exact public API:

1. **`AllocError`** — `InvalidSize`, `OutOfMemory`, `InvalidFree(usize)`, `OutOfBounds { offset, len }`, with `Display` + `Error`. **`size_class(bytes) -> usize`** — smallest power of two `>= max(16, bytes)`.
2. **`Allocator`** — `new(capacity)` (capacity rounded down to a multiple of 8; one initial free block), `capacity()`, `num_allocations()`, `num_free_blocks()`, `allocated_bytes()` (sum of usable payload sizes = block total − 8), `free_bytes()`, `largest_free_block()`, `internal_fragmentation()`.
3. **`alloc(size) -> Result<usize, AllocError>`** — first-fit (lowest fitting address), split when remainder ≥ 16, returns payload offset (block start + 8); `size == 0` → `InvalidSize`, no fit → `OutOfMemory`.
4. **`free(offset) -> Result`** — exact payload pointer only; interior/double/unknown → `InvalidFree(offset)`; coalesce with both neighbours.
5. **`write(offset, data)` / `read(offset, len)`** — range must lie inside one allocation's usable payload, else `OutOfBounds`.
6. **`Heap` (GC)** — `new(capacity_bytes)`, `allocator()`, `len()`, `is_empty()`, `contains(id)`, `alloc(value: i64, num_fields) -> Result<ObjId, GcError>` (ids are `usize`, never reused), `value(id)`, `field_count(id)`, `get_field(id, field)`, `set_field(id, field, Option<ObjId>)`, `add_root(id)` (idempotent), `remove_root(id) -> bool`, `is_root(id)`, `roots() -> Vec<usize>` (sorted), `color_of(id)`, `mark_count()` (pure preview), `collect() -> GcReport { marked, swept, remaining }`.
7. **`GcError`** — `UnknownObject(usize)`, `InvalidField { object, field }`, `Alloc(AllocError)` (with `From<AllocError>`); **`Color`** — `White | Gray | Black`.

Constraints: std only, safe Rust, no recursion in marking, deterministic allocation (first-fit + coalescing makes every offset reproducible).

Run the tests:

```bash
./learn test 03-05
```

---

## 4. Further Reading

- Wilson, Johnstone, Neely & Boles, *Dynamic Storage Allocation: A Survey and Critical Review* (1995) — first-fit vs best-fit, splitting/coalescing theory.
- Jones, Hosking & Moss, *The Garbage Collection Handbook*, Ch. 4–5 — tri-color marking invariants and sweep variants.
- Simon Peyton Jones et al., *Haskell*: GHC runtime papers on generational GC — why mark-sweep is only phase one in production.
- Linux `slab`/`slub` allocator documentation — size-class segregation in the kernel.
