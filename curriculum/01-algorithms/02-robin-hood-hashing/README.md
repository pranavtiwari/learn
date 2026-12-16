# Lesson 01-02: Hash Tables & Robin Hood Hashing

**Track:** `01-algorithms` | **Difficulty:** L1 (Foundations) | **Language:** Python | **Est. Time:** 60 min

---

## 1. Why This Matters

Hash tables are the single most heavily used data structure in production software—powering Python `dict`, Go `map`, Rust's `HashMap` (SwissTable), database hash joins, and in-memory caches. On paper every variant looks like $O(1)$, yet two implementations can differ by 5×–20× in throughput and p99 latency.

Textbook courses often stop at **separate chaining**: an array of linked lists. On real CPUs, linked lists are slow because every pointer hop risks a main-memory cache miss (~100 ns vs. ~1 ns for L1 cache) and defeats hardware prefetching. Modern high-performance hash tables instead use **open addressing**: entries sit directly inside one contiguous backing array so probing scans sequential 64-byte cache lines.

Naive linear probing improves locality but creates **primary clustering** and long probe-sequence tails under load, while naive deletion leaves **tombstones** that rot performance. **Robin Hood hashing** with **backward-shift deletion** eliminates both problems with two crisp invariants.

---

## 2. Core Mental Model

### 2.1 Separate Chaining vs. Linear Probing vs. Robin Hood

| Property | Separate Chaining | Linear Probing | Robin Hood + Backward-Shift |
|---|---|---|---|
| Memory layout | Array + heap nodes | Contiguous array | Contiguous array |
| Cache behavior | Pointer chasing | Sequential cache lines | Sequential cache lines |
| Max probe length (PSL) | Skewed chains | $O(\log n)$–$O(n)$ clusters | Compressed ($O(\log \log n)$ expected) |
| Deletion strategy | Unlink node | Tombstone (`DELETED`) | Backward-shift (no tombstones) |
| Healthy load factor | 0.75–1.0 | 0.50–0.65 | 0.70–0.85 |

Define a slot's **probe distance** `d` from its ideal home bucket `ideal = hash(key) % capacity`:

```text
probe_distance(slot, ideal) = (slot - ideal) % capacity
```

The modulo handles wraparound from `capacity - 1` back to `0`.

### 2.2 Robin Hood Insertion: "Steal from the Rich, Give to the Poor"

When inserting `(key, value)` starting at `slot = ideal` with `d = 0`:

1. If `buckets[slot]` is empty → place `(key, value, ideal)` here, increment `_size`, and return.
2. If `buckets[slot]` holds `key` → overwrite the value in place (without incrementing `_size`) and return.
3. If `buckets[slot]` holds another key at distance `existing_d = (slot - existing_ideal) % capacity`:
   - If `existing_d < d`, the resident is **"richer"** (closer to home). **Swap** our entry into `slot` and keep probing forward with the displaced entry and `d = existing_d + 1`.
   - Otherwise, step `slot = (slot + 1) % capacity` and `d += 1`.

**Worked trace** (`capacity = 8`, inserting `A(h=2)`, `B(h=2)`, `C(h=3)`, `D(h=2)`):

```text
put(A, h=2): slot 2 empty        -> [ _, _, A(d=0), _, _, _, _, _ ]
put(B, h=2): slot 2 has A(d=0)   -> [ _, _, A(d=0), B(d=1), _, _, _, _ ]
put(C, h=3): slot 3 has B(d=1)   -> [ _, _, A(d=0), B(d=1), C(d=1), _, _, _ ]
put(D, h=2): slot 2: A(d=0), D->d=1; slot 3: B(d=1), D->d=2
             slot 4: C(d=1 < 2)! C is richer -> SWAP D in, push C to slot 5 (d=2)
             final:              -> [ _, _, A(d=0), B(d=1), D(d=2), C(d=2), _, _ ]
```

Swapping keeps max probe distance at `2` across all four entries instead of letting `D` drift to `d = 3`.

### 2.3 Early-Exit Lookup

During `get(key)` or `__contains__(key)`, probe from `ideal` with `d = 0, 1, ...`:
- Empty slot → `key` is absent.
- Matching key → return value.
- `existing_d < d` → **early exit**: `key` cannot appear later in this run (otherwise it would have stolen this slot), cutting unsuccessful search time roughly in half.

### 2.4 Backward-Shift Deletion (No Tombstones)

Clearing a deleted slot outright breaks probe chains for keys further down the run, while `DELETED` tombstones degrade lookups over time. **Backward-shift deletion** repairs the run immediately after clearing `idx`:

1. Inspect `next_idx = (idx + 1) % capacity`.
2. Stop if `buckets[next_idx]` is empty **or** has `probe_distance == 0` (already in its ideal slot).
3. Otherwise shift `buckets[next_idx]` back into `idx` (its probe distance drops by 1), clear `buckets[next_idx]`, set `idx = next_idx`, and repeat.

```text
Before delete(B):  [ A(d=0) | B(d=0) | C(d=1) | D(d=2) | E(d=0) | empty ]
Clear B at 1:      [ A(d=0) |  gap   | C(d=1) | D(d=2) | E(d=0) | empty ]
Shift C, D back:   [ A(d=0) | C(d=0) | D(d=1) |  gap   | E(d=0) | empty ]
Check E at 4:      d=0 -> STOP!
```

### Failure Modes & Edge Cases

- **Updating at high load:** Check if `key` already exists (or resize only when inserting a new key would push `(size + 1) / capacity > max_load_factor`) so updating an existing key never triggers an unnecessary `2x` rehash.
- **Storing `None` values:** `m.put("k", None)` must report `"k" in m == True` and return `None` (not `default`) on `get("k", "fallback")`. Represent empty buckets as `None` and occupied slots as `(key, value, ideal)` tuples.
- **Wraparound modulo `capacity`:** Both `probe_distance` and `(idx + 1) % capacity` must wrap around index `capacity - 1 -> 0`.
- **Constructor bounds:** Reject `initial_capacity < 1` or `max_load_factor` outside `[0.1, 1.0)` with `ValueError`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 01-02
```

Open `work/01-02/hash_table.py` and implement `RobinHoodHashMap` in pure Python stdlib:

1. `__init__(initial_capacity=8, max_load_factor=0.7)`, `capacity`, `__len__()` — already scaffolded.
2. `put(key, value) -> None` — update existing key in place, or insert with Robin Hood swapping and `2x` rehash when load factor exceeds `_max_load_factor`.
3. `get(key, default=None) -> Any` — probe with early exit (`existing_d < d`), preserving `None` values.
4. `__contains__(key) -> bool` — membership test respecting `None` values.
5. `delete(key) -> bool` — backward-shift deletion with wraparound; return `True` if removed, `False` if absent.
6. `keys() -> Iterator[Any]` — yield all stored keys.

Run the automated test suite:
```bash
./learn test 01-02
```

---

## 4. Further Reading

- [`../../../papers/what-every-programmer-should-know-about-memory.md`](../../../papers/what-every-programmer-should-know-about-memory.md) — why 64-byte cache lines make contiguous open addressing beat pointer-chasing chains.
- Pedro Celis, *Robin Hood Hashing* (1986 PhD Thesis) — probe-distance variance and early-exit proofs.
- Matt Kulukundis, *Designing a Fast, Efficient, Cache-friendly Hash Table, Step by Step* (CppCon 2017) — Abseil SwissTable in production.
- Emmanuel Goossaert, *Robin Hood Hashing should be your default Hash Table implementation* (2013) — backward-shift deletion benchmarks.
