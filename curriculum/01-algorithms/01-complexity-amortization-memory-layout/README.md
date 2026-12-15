# Lesson 01-01: Complexity, Amortization & Memory Layout

**Track:** `01-algorithms` | **Difficulty:** L1 (Foundations) | **Language:** Python | **Est. Time:** 60 min

> **Learning objectives:** prove O(1) amortized append/shrink bounds with the accounting and potential methods; build a dynamic array and ring buffer with geometric growth and hysteresis shrinking; reason about cache-locality vs. pointer-heavy structures.

---

## 1. Why This Matters

Every production sequence type — Python's `list`, Go's `slice`, Rust's `Vec`, Java's `ArrayList` — is a **dynamic array**: one contiguous block of memory plus a length and a capacity. It is the simplest data structure that is fast *and* cache-friendly, and understanding *why* its append is cheap despite occasionally copying everything is the doorway to amortized analysis, a technique reused for hash-table resizing (Lesson 01-02), union-find, and splay trees.

The hardware constraint underneath: a cache miss to main memory costs roughly 100 ns, while sequential access to an already-loaded cache line is nearly free. A layout that walks memory in order beats a layout that chases pointers, even when both do the same number of "operations" on paper.

---

## 2. Core Mental Model

### Worst Case vs. Amortized Cost

Big-O *worst case* (`Θ(n)` for the append that triggers a resize) describes a single operation. **Amortized** analysis describes the average cost over a sequence of operations: total cost ÷ number of operations. Most appends are O(1); the rare expensive ones are paid for by the cheap ones before them.

### Geometric Growth: Why Doubling Works

Starting at capacity 4, resizes copy 4, then 8, then 16, … elements. After `n` appends the total copying is a geometric series:

```text
copies(n) = 4 + 8 + 16 + ... + n/2  <  n
```

So total work for `n` appends is `n` stores + `< n` copies `= O(n)`, i.e. **O(1) amortized per append** — even though one append costs Θ(n). Doubling is essential: growing by a constant (say +8 slots) makes total copying quadratic, Θ(n²).

### Accounting & Potential Methods (Sketch)

- **Accounting method:** charge each append 3 credits. One pays for storing the item; each resize that copies an element spends a stored credit. Because capacity doubled since that element was copied, it prepaid enough credits — the account never goes negative, so amortized cost is O(1).
- **Potential method:** define `Φ = max(0, 2·size − capacity)` (unused headroom banking in the bank). A cheap append raises `Φ` by ≤ 2; a resizing append spends banked potential to pay for Θ(n) copies while `Φ` stays ≥ 0. Amortized cost = actual cost + ΔΦ = O(1) either way.

### Hysteresis: Shrink at Quarter-Full, Not Half-Full

If we shrank at half-full (size = capacity/2 → new capacity = size), the next append would immediately grow again — Θ(n) work per operation, forever (thrashing). Instead: halve only when `size ≤ capacity // 4`. After a shrink the array is at most half full, so at least `capacity/4` cheap appends/pops must occur before the next resize in either direction. Alternating append/pop can therefore never trigger repeated resizing.

### Contiguous Arrays vs. Pointer Chasing

```text
Array:      [v0][v1][v2][v3]...          one cache line holds many values
Linked list: head -> node -> node -> ...  every hop may miss cache, + malloc overhead
```

Iteration over an array prefetches perfectly; iteration over a linked list is a chain of dependent loads the CPU cannot prefetch. Same asymptotic traversal, very different constant — which is why this lesson instruments *copies* (the real cost driver) rather than counting abstract "steps".

### The Ring Buffer: No Resizing at All

A `RingBuffer` keeps a fixed array and a head index. When full, writing at `_head` overwrites the oldest element and advances the head — every operation is O(1) *worst case*, and iteration wraps with modular arithmetic. This is the pattern inside lock-free queues, audio buffers, and log tailing.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 01-01
```

Open `work/01-01/amortized.py` and implement two classes:

**`DynamicArray(initial_capacity: int = 4)`** — `ValueError` if `< 1`. Backed by a list of exactly `capacity` slots (`None` padding). Properties: `capacity`, `copy_count` (total elements copied by all resizes), `resize_count`. Track an internal append count for instrumentation.

1. `append(item)` — if full, grow to `max(1, 2 * capacity)` first, copying existing elements (`copy_count += size`, `resize_count += 1`).
2. `amortized_cost() -> float` — `(copy_count + appends) / max(1, appends)`; `0.0` when nothing was appended.
3. `__getitem__` / `__setitem__` — list-style indices (negatives from the end); `IndexError` out of range.
4. `pop()` — `IndexError` if empty; remove/return last; then shrink to `max(initial_capacity, capacity // 2)` **only** when `size <= capacity // 4` and `capacity > initial_capacity` (copies counted as above). Never shrink below the initial capacity.
5. `__len__`, `__iter__` over live elements in order.

**`RingBuffer(capacity: int)`** — `ValueError` if `< 1`; fixed capacity, overwrites oldest when full.

6. `append(item)`, `popleft()` (`IndexError` if empty, returns oldest), `__len__`, `__iter__` (oldest → newest), `__getitem__` (0 = oldest, −1 = newest, `IndexError` out of range), properties `capacity` and `is_full`.

Complexity targets (checked by the tests): growth from initial 4 reaches capacity 8 on the 5th append and 16 on the 9th; after 1000 appends `copy_count < 2000` and `amortized_cost() < 3.0`; popping from 9 items (capacity 16) down to 8 keeps capacity 16, down to 4 shrinks to 8, down to 2 shrinks to 4.

Run the automated test suite:

```bash
./learn test 01-01
```

---

## 4. Further Reading

- Cormen, Leiserson, Rivest & Stein, *Introduction to Algorithms* (CLRS), Chapter 17: Amortized Analysis — aggregate, accounting, and potential methods, with dynamic tables as the running example.
- Sedgewick & Wayne, *Algorithms* (4th ed.), §1.3 / §3.5: resizing arrays and the doubling/hysteresis policies behind Java's `ArrayList`.
- "What Every Programmer Should Know About Memory" (Drepper, 2007): cache lines, prefetching, and why sequential layout wins.
