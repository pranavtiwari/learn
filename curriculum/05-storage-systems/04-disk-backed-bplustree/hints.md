# Hints for 05-04: Disk-Backed B+Tree Index

## Level 1 — Separating Page Serialization from Tree Logic
Create clean in-memory structs `leafPage` (`entries []Entry`, `nextPage uint32`) and `internalPage` (`keys []string`, `children []uint32`), along with `serializeLeaf` / `deserializeLeaf` and `serializeInternal` / `deserializeInternal` that pack/unpack into exact `[4096]byte` buffers.
Measure serialized byte size directly (`leafByteSize(entries) <= PageSize`) so any key/value lengths fit cleanly inside 4 KB!

## Level 2 — Buffer Pool Manager (`fetchPage` / `allocPage`)
Use `container/list` + `map[uint32]*list.Element` for an $O(1)$ LRU cache of `cachedPage{id, data [PageSize]byte, dirty bool, pinCount int}`.
- Always unpin pages (`defer bp.unpin(id, isDirty)`) so eviction never gets stuck when `poolSize` is small (e.g., `poolSize = 8`).
- On `Flush()`, write Page 0 (header: `rootPageID`, `nextPageID`) and all dirty pages in the pool, then call `file.Sync()`.

## Level 3 — Recursive Insert & Sibling Range Scan
Recursive helper `insert(pageID uint32, key string, val []byte) (promotedKey string, rightChild uint32, split bool, err error)`:
- **Leaf:** binary-search `key`. Update in place if found; otherwise insert sorted. If `leafByteSize <= PageSize`, write back and return `split = false`. Otherwise split at midpoint `mid := len(entries)/2`, link `left.nextPage = rightID`, `right.nextPage = oldNext`, and return `(right.entries[0].Key, rightID, true, nil)`.
- **Internal:** find child `idx`, recurse. If child didn't split, return. Otherwise insert `(promotedKey, rightChild)` at `idx`. If `internalByteSize > PageSize`, split around `mid := len(keys)/2`: push `keys[mid]` up, keep `keys[:mid]` + `children[:mid+1]` on left and `keys[mid+1:]` + `children[mid+1:]` on right!
- **Scan(start, end):** Find the leaf containing `start`, binary-search the first entry `>= start`, and follow `nextPage` until `entry.Key >= end` or `nextPage == 0`.
