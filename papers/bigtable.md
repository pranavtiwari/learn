# Paper Distillation: *Bigtable: A Distributed Storage System for Structured Data*

**Authors:** Fay Chang, Jeffrey Dean, Sanjay Ghemawat, Wilson C. Hsieh, Deborah A. Wallach, Mike Burrows, Tushar Chandra, Andrew Fikes & Robert E. Gruber (*OSDI*, 2006) | **Difficulty:** L3 (Systems Engineer)  
**Paired Lessons:** `05-03` (LSM-Trees), [`06-03`](../curriculum/06-distributed-systems/03-consistent-hashing/README.md), [`05-01`](../curriculum/05-storage-systems/01-write-ahead-log/README.md)

---

## 1. The Core Problem

GFS stores multi-GB append-only files well, and MapReduce processes them in batch—but Google also needed **low-latency random reads/writes** across petabytes of structured data (web index, Maps tiles, analytics) without paying the scaling limits of full relational joins across 1,000 nodes.

---

## 2. Key Mechanisms & Trade-offs

- **Data Model:** A sparse, distributed, persistent multi-dimensional sorted map:
  `(row_key: string, column_key: string, timestamp: int64) → bytes`
  - **Sorted by `row_key`** (enables fast range scans and prefix locality—unlike hash-partitioned KV stores).
  - **Column Families:** Columns grouped together on disk (`locality groups`) so rarely accessed columns aren't read during hot scans.
- **Architecture: Tablets + Chubby + GFS + SSTables:**
  - Tables split dynamically by row-key range into ~100–200 MB **Tablets**, each served by **exactly one Tablet Server** at a time (no split-brain writes!).
  - **Shared-Nothing Storage on GFS:** Tablet Servers don't own local disks—they write a WAL and immutable **SSTables** (LSM-style) directly to **GFS**. Moving a tablet on server crash takes seconds because the new server just opens the existing SSTables on GFS!
  - **Chubby Lock Service (Paxos):** Holds the root tablet location (`B+Tree-like 3-level hierarchy` cached at clients) and issues exclusive leases so two Tablet Servers never serve the same tablet simultaneously.
- **Compactions & Bloom Filters:** Minor compaction flushes Memtable → SSTable; major compaction merges SSTables and purges tombstones; Bloom filters skip SSTables missing a row key.

---

## 3. Production Failure Modes & Subtle Gotchas

- **Monotonic Row Keys (The Timestamp Hot-Spot):** Using sequential timestamps or auto-increment IDs as the leading `row_key` sends **100% of writes to the single last tablet**! Fix: reverse timestamps, hash-prefix, or salt keys.
- **Chubby Session Expiry:** If a GC pause prevents a Tablet Server from renewing its Chubby lease, it must immediately self-terminate/stop serving writes to prevent split-brain.

---

## 4. Engineer's Takeaway
> Decoupling **compute** (stateless Tablet Servers) from **replicated storage** (GFS SSTables) via a **strongly consistent lease coordinator** (Chubby) lets a petabyte-scale database recover from node crashes in seconds.
