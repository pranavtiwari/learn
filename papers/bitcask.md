# Paper Distillation: *Bitcask: A Log-Structured Hash Table for Fast Key/Value Data*

**Authors:** Justin Sheehy & Andy Smith (Basho Technologies, 2010) | **Difficulty:** L2 (Builder)  
**Paired Lessons:** [`05-01`](../curriculum/05-storage-systems/01-write-ahead-log/README.md), [`05-02`](../curriculum/05-storage-systems/02-bitcask-kv/README.md)

---

## 1. The Core Problem

Classic B-Tree storage engines suffer random disk seeks on writes and multi-level page traversal on reads. How do you build a persistent key-value engine that achieves:
- **Zero random disk I/O on writes**, and
- **At most 1 disk seek per read** ($O(1)$ predictable latency),
while remaining simple enough to trust in production?

---

## 2. Key Mechanisms & Trade-offs

- **Append-Only Log Segments + In-Memory KeyDir:**
  - All writes (`Put`) and deletes (`Delete` tombstones) append sequentially to the active log file (`[CRC32 | Timestamp | KeyLen | ValLen | Key | Value]`).
  - An in-memory hash table (**KeyDir**) maps every live `key → (file_id, value_size, value_offset, tstamp)`.
  - `Get(key)` performs **one hash lookup in RAM** and **one `pread`/`ReadAt` on disk**.
- **Segmented Compaction & Hint Files:**
  - Once an active file reaches a size threshold, it is sealed (immutable) and a new active file opens.
  - Background **merge/compaction** reads immutable files, drops overwritten keys and tombstones, and writes compact live segments.
  - **Hint Files:** Alongside each compacted file, Bitcask writes a tiny `hint` file (just keys + offsets, no values) so crash recovery rebuilds KeyDir in seconds without reading gigabytes of values!

---

## 3. Production Failure Modes & Subtle Gotchas

- **RAM Limit on Key Count:** Every key (and its KeyDir metadata) **must fit in RAM**—Bitcask is unsuitable for billions of tiny keys on small-RAM nodes.
- **No Range Scans:** Hash indexing gives $O(1)$ point lookups, not sorted `SCAN start..end` queries (use LSM-Trees or B+Trees for ranges).
- **Compaction Disk-Space Spike:** Merging old segments requires temporary disk headroom for the new compacted output before unlinking the old files.

---

## 4. Engineer's Takeaway
> When your key set fits in memory, pairing an append-only log with an in-memory offset index gives you sequential write throughput, $O(1)$ single-seek reads, and effortless crash recovery.
