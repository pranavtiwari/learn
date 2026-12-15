# Paper Distillation: *What Every Programmer Should Know About Memory*

**Author:** Ulrich Drepper (2007) | **Difficulty:** L2 (Builder)  
**Paired Lessons:** `01-01`, [`01-02`](../curriculum/01-algorithms/02-robin-hood-hashing/README.md), `03-04`, `12-01`

---

## 1. The Core Problem

CPUs got thousands of times faster while DRAM latency barely improved (`~80–100 ns`). A single main-memory cache miss stalls a modern CPU core for **200–300 clock cycles**—enough time to execute hundreds of arithmetic instructions.

Big-$O$ complexity hides a 10x–50x performance gap: two $O(N)$ algorithms behave completely differently depending on **cache locality**, **prefetching**, and **cache-line sharing**.

---

## 2. Key Mechanisms & Trade-offs

- **The Cache Hierarchy & 64-Byte Cache Lines:**
  - Memory moves between RAM and L1/L2/L3 caches in **64-byte cache lines**, never individual bytes.
  - Sequential scans (`vector`/`slice`/open-addressed hash table) use all 64 bytes per fetch and trigger the CPU's **hardware prefetcher** automatically.
  - Pointer-chasing (`linked lists`, `std::map`, boxed object graphs) stalls on every hop because the CPU cannot compute the next address until the current load returns from DRAM!
- **Data-Oriented Design (SoA vs. AoS):**
  - If a hot loop checks only `user.active`, packing `struct User { ... 128 bytes ... }` (**Array of Structs**) wastes 95% of cache bandwidth. **Struct of Arrays** (`active[]`, `ids[]`) packs 64 booleans into one cache line.
- **False Sharing Across Cores:**
  - If Thread 1 writes `counters[0]` and Thread 2 writes `counters[1]` inside the **same 64-byte cache line**, MESI cache-coherency bounces ownership back and forth across cores, destroying multi-core scaling!
  - Fix: pad per-thread/per-shard hot variables to 64-byte boundaries (`alignas(64)`).
- **TLB & Virtual Memory:** Virtual-to-physical translation misses cost extra cycles; huge pages (`2 MB`) reduce TLB pressure on multi-GB heaps.

---

## 3. Production Failure Modes & Subtle Gotchas

- **Multi-Threaded Slowdown:** Adding 8 threads to a shared counter array without cache-line padding often runs *slower* than 1 thread due to false sharing.
- **Unbounded Cache-Line Strides:** Power-of-two array strides (e.g., column walks on $4096 \times 4096$ matrices) cause **cache set conflict misses** (thrashing a small subset of associativity ways).

---

## 4. Engineer's Takeaway
> Modern CPUs are memory-bound, not compute-bound: pack hot data contiguously, eliminate pointer chasing, and never let two threads write to the same 64-byte cache line.
