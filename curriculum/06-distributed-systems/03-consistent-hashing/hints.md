# Hints for 06-03: Consistent Hashing

## Level 1 — Data Structures
Keep:
- `keys []uint32`: sorted slice of all virtual node hash positions on the ring.
- `vnodeToNode map[uint32]string`: maps each ring position back to its physical node name.
- `nodes map[string]struct{}`: tracks registered physical nodes so `AddNode` is idempotent and you know the total count of unique physical nodes.

Use a fast, well-distributed hash like `hash/fnv` (`fnv.New32a()`) or `crypto/sha256` (taking the first 4 bytes as `uint32`). Note: `sha256` gives superior avalanche/uniformity for short strings like `"node-1#0"`!

## Level 2 — Clockwise Lookup with Binary Search
`sort.Search` finds the first index `idx` where `r.keys[idx] >= h` in $O(\log V)$ time:
```go
idx := sort.Search(len(r.keys), func(i int) bool {
    return r.keys[i] >= h
})
if idx == len(r.keys) {
    idx = 0 // wrap around the ring
}
```

## Level 3 — Distinct Physical Nodes for `GetNodes`
Start at `idx` from the binary search and walk `(idx + step) % len(r.keys)` for `step := 0; step < len(r.keys) && len(result) < target; step++`.
Use a `seen := make(map[string]struct{}, target)` map to skip duplicate virtual nodes belonging to a physical node you've already picked. Cap `target` at `min(count, len(r.nodes))`.
