# Lesson 01-02: Hash Tables & Robin Hood Hashing

**Track:** `01-algorithms` | **Difficulty:** L1 (Foundations) | **Language:** Python | **Est. Time:** 60 min

---

## 1. Why This Matters

Hash tables are the single most heavily used data structure in production software—powering Python dicts, Go maps, Rust's `HashMap` (SwissTable), database hash joins, and in-memory caches.

Textbook courses often stop at **separate chaining** (an array of linked lists). In real hardware, linked lists are slow because every pointer hop risks an **L1/L2 cache miss** (~1 ns vs ~100 ns for main memory). Modern high-performance hash tables use **open addressing**: every entry lives directly inside one contiguous array so probing walks sequential cache lines.

---

## 2. Core Mental Model

### Linear Probing & Its Flaw
In linear probing, if slot `i = hash(key) % capacity` is occupied, we check `i+1, i+2, ...` (wrapping around).
- **Upside:** Sequential memory access is super cache-friendly.
- **Downside:** Keys cluster together. As load factor grows, some keys end up far from their ideal slot—creating high **probe sequence length (PSL)** variance and terrible tail latency.

### Robin Hood Hashing: "Steal from the Rich, Give to the Poor"
Define a key's **probe distance** `d` as how many slots it sits past its ideal bucket:
```text
probe_distance(slot, ideal) = (slot - ideal) % capacity
```
When inserting `(key, value)` with current probe distance `d`:
- If the slot is empty → place it there.
- If the slot holds the same key → overwrite the value.
- If the slot holds a different key whose probe distance `existing_d < d` (**it is "richer" — closer to home than us**):
  - **Swap** our entry into this slot and continue probing with the displaced entry!

This simple invariant dramatically shrinks the worst-case probe distance, keeping lookups fast even at 70–85% load factors.

### Backward-Shift Deletion (No Tombstones!)
Naive open-addressing deletion writes a `DELETED` tombstone so searches don't stop early—but tombstones accumulate and degrade performance.

With **backward-shift deletion**, after removing the entry at `idx`, we inspect `next_idx = (idx + 1) % capacity`:
- If `next_idx` is empty, or its entry has `probe_distance == 0` (it is already in its ideal home), stop!
- Otherwise, shift `next_idx` backward into `idx` (its probe distance drops by 1), advance `idx = next_idx`, and repeat.

```text
Before delete(B):  [ A(d=0) | B(d=0) | C(d=1) | D(d=2) | empty ]
Delete B:          [ A(d=0) |  gap   | C(d=1) | D(d=2) | empty ]
Shift C & D back:  [ A(d=0) | C(d=0) | D(d=1) | empty  | empty ]
```

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 01-02
```

Open `work/01-02/hash_table.py` and implement `RobinHoodHashMap`:
1. `put(key, value)` — insert or update using Robin Hood swapping; resize (2x capacity) when load factor exceeds `0.7`.
2. `get(key, default=None)` — retrieve value (you can even early-exit when `d > existing_d`!).
3. `delete(key)` — remove key using backward-shift deletion; return `True` if removed, `False` if absent.
4. `__len__`, `__contains__`, and `keys()`.

Run the automated test suite:
```bash
./learn test 01-02
```

---

## 4. Further Reading
- Pedro Celis, *Robin Hood Hashing* (1986 PhD Thesis)
- Matt Kulukundis, *Designing a Fast, Efficient, Cache-friendly Hash Table, Step by Step* (CppCon — SwissTable / Abseil)
