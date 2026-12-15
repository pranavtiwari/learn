# Paper Distillation: *The Log-Structured Merge-Tree (LSM-Tree)*

**Authors:** Patrick O'Neil, Edward Cheng, Dieter Gawlick & Elizabeth O'Neil (*Acta Informatica*, 1996) | **Difficulty:** L3 (Systems Engineer)  
**Paired Lessons:** `05-03` (LSM-Trees, Memtables & SSTables), [`05-01`](../curriculum/05-storage-systems/01-write-ahead-log/README.md)

---

## 1. The Core Problem

In write-heavy workloads (logs, time-series, high-churn KV stores like RocksDB/Cassandra/LevelDB), B+Trees perform poorly: updating scattered random keys forces 4 KB–16 KB disk pages to be read, modified, and written back randomly (**high write amplification** and slow disk seeks).

Unlike Bitcask, we also need **sorted range scans** and **datasets much larger than RAM**.

---

## 2. Key Mechanisms & Trade-offs

- **Write Path (RAM + Sequential WAL):**
  1. Append mutation to an on-disk **WAL** for crash durability.
  2. Insert into an in-memory sorted structure (**Memtable**, e.g., SkipList or Red-Black Tree).
  3. When Memtable reaches ~64 MB, freeze it and flush sequentially to disk as an immutable **Sorted String Table (SSTable)** at Level 0 (`L0`).
- **Compaction (Size-Tiered vs. Leveled):**
  - **Leveled Compaction** (LevelDB/RocksDB): Levels $L_0, L_1, L_2, \dots$ grow by $10\times$ per level; within $L_{k \ge 1}$, SSTables have non-overlapping key ranges. Merging $L_k$ into $L_{k+1}$ bounds space amplification (~1.1x) and read fan-out at the cost of higher write amplification.
  - **Size-Tiered Compaction:** Merges similarly sized runs together—lower write amplification, higher temporary space spikes (up to 2x).
- **Read Path & Bloom Filters:**
  - Lookups check Memtable → immutable Memtables → $L_0$ files → $L_1..L_k$ (binary search via sparse index).
  - **Bloom filters** per SSTable eliminate ~99% of unnecessary disk reads for missing keys!

---

## 3. Production Failure Modes & Subtle Gotchas

- **Write Stalls:** If Memtables flush faster than background compaction can drain $L_0$, $L_0$ piles up, read latency collapses, and the engine stalls incoming writes.
- **Tombstone Accumulation:** Deleting millions of keys writes tombstone markers that **slow down range scans** until compaction finally purges them at the bottommost level.
- **Compaction CPU/I/O Spikes:** Unthrottled compaction saturates NVMe bandwidth and blows up foreground p99 latency (*The Tail at Scale*!).

---

## 4. Engineer's Takeaway
> LSM-Trees trade background sequential compaction work for blazing write speed and high compression ratios—tame them with Bloom filters, rate-limited compaction, and careful tombstone hygiene.
