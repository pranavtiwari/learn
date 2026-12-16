# Hints for 03-05: Memory Allocators & Garbage Collection

## Level 1 — Two maps, one invariant
The allocator is two ordered maps: `free: start -> total` and `allocated: payload -> {total, requested}`, plus the byte heap. Block start = payload − 8. Keep `allocated_bytes (Σ total−8) + 8·num_allocations + free_bytes == capacity` true after every operation; when a check fails you have lost or double-counted a block. First-fit is simply the first entry of the free map (ascending `BTreeMap` order) whose size fits.

## Level 2 — Split, absorb, coalesce
On alloc: candidate total is `align8(size + 8)` (min 16). Remove the block; if `block − total >= 16`, insert the remainder as a new free block at `start + total`, else allocate the whole block (the surplus is internal fragmentation — `usable = total − 8`, frag = `usable − requested`). On free: remove the allocation, then merge with a free block starting exactly at `start + total` (next), and with a free block ending exactly at `start` (prev — find it by scanning free entries for `s + sz == start`, or keep the map keyed so the predecessor is one step back).
Range checks for `read`/`write` compare against each allocation's payload interval `[payload, payload + usable)`: headers, free space, and cross-allocation spans all fail with `OutOfBounds`.

## Level 3 — Iterative tri-color, then sweep through the allocator
Reset all colors to White. Seed the stack with roots painted Gray. Loop: pop an id; if it is Gray, paint Black and push every White child as Gray (skip missing ids defensively). That loop is the whole marking — cycles terminate because Black nodes are never re-pushed, and depth is heap-bound (a `Vec` stack), never call-stack-bound. `mark_count` is the same walk with a local visited set and no color writes.
Sweep: collect White ids first (don't mutate while iterating), remove each object and `allocator.free(its payload offset)` — the free-list coalescing from Level 2 then reassembles big holes automatically. Survivors stay Black until the next collect resets them; new allocs are White.
Pitfall: roots must be painted before their children are examined, and a root that was removed between collects is just an ordinary object — the reset-and-walk handles it with no special cases.
