# Hints for 01-02: Robin Hood Hashing

## Level 1 — Entry Representation
Store a small object (e.g. a `@dataclass` or list `[key, value, dist]`) in each bucket, or `None` for empty slots.
Tracking `dist` (the current probe distance from the key's ideal slot) directly on each entry makes Robin Hood comparisons and backward-shift deletion $O(1)$ without recomputing hashes.

## Level 2 — Insertion & Swapping
Before inserting, check if `(self._size + 1) / self._capacity > self._max_load_factor`. If so, double `self._capacity` and re-insert all existing entries.
During probing:
```python
idx = hash(key) % self._capacity
dist = 0
while True:
    entry = self._buckets[idx]
    if entry is None:
        self._buckets[idx] = _Entry(key, value, dist)
        self._size += 1
        return
    if entry.key == key:
        entry.value = value
        return
    if entry.dist < dist:
        # Swap current (key, value, dist) with entry
        ...
    idx = (idx + 1) % self._capacity
    dist += 1
```

## Level 3 — Backward-Shift Deletion
Once you find the matching key at `idx`:
1. Decrement `self._size`.
2. Loop:
   - `next_idx = (idx + 1) % self._capacity`
   - `next_entry = self._buckets[next_idx]`
   - If `next_entry is None or next_entry.dist == 0`: set `self._buckets[idx] = None` and return `True`.
   - Otherwise, move `next_entry` into `self._buckets[idx]`, decrement `next_entry.dist -= 1`, and set `idx = next_idx`.
