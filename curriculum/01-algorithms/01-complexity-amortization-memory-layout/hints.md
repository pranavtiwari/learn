# Hints for 01-01: Complexity, Amortization & Memory Layout

## Level 1 — Maintain the Invariants Explicitly
Track `_size`, `_capacity`, `_copies`, `_resize_count`, and `_appends` as separate counters, and keep the backing list at exactly `_capacity` slots with `None` padding past `_size`.
Every resize allocates a fresh list of the new capacity, copies only the live elements (`0 .. _size - 1`), adds that many to `_copies`, and bumps `_resize_count` exactly once. If appends, pops, and resizes all update the same few counters, the tests for `amortized_cost()` and the hysteresis thresholds become arithmetic, not guesswork.

## Level 2 — Growth, Shrink, and the Quarter-Full Rule
Grow only when an append would overflow: if `_size == _capacity`, resize to `max(1, 2 * _capacity)` *before* storing the new item.
Shrink only in `pop()`, and only when all three hold: `_size <= _capacity // 4`, `_capacity // 2 >= _initial_capacity`, and `_capacity > _initial_capacity`; the new capacity is `max(_initial_capacity, _capacity // 2)`. Shrinking at half full would thrash — after shrinking to half, size is already at capacity, so the very next append grows again. For the ring buffer, keep a `_head` slot for the oldest element: a new item goes at `(_head + _size) % _capacity`, and when the buffer is full it overwrites `_data[_head]` and advances `_head` by one.

## Level 3 — Index Normalization and Wrap-Around Pitfalls
For list-style indexing, fold negatives with `index += _size` *once*, then bounds-check `0 <= index < _size` and raise `IndexError` — do not reuse Python's own list indexing on the padded backing array, which would happily return `None` padding or accept indices up to `_capacity`.
For `RingBuffer.__getitem__`, normalize against `_size` (0 = oldest, -1 = newest) and only then map to a physical slot with `(_head + index) % _capacity`, so a wrapped buffer still reports oldest-to-newest order. In `RingBuffer.append` on a full buffer, remember the overwrite *is* the insertion: `_size` stays at capacity and only `_head` moves.
