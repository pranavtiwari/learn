# Paper Distillation: *The Google File System (GFS)*

**Authors:** Sanjay Ghemawat, Howard Gobioff & Shun-Tak Leung (*SOSP*, 2003) | **Difficulty:** L2 (Builder)  
**Paired Lessons:** [`05-01`](../curriculum/05-storage-systems/01-write-ahead-log/README.md), `06-04` (Replication & Quorums)

---

## 1. The Core Problem

In 2003, POSIX/NFS filesystems assumed expensive, reliable hardware and tiny files. Google needed a multi-petabyte filesystem across **thousands of cheap commodity Linux boxes** where disk, RAM, and network failures happen **every single day**—optimized for multi-GB files, large streaming reads, and concurrent appends.

---

## 2. Key Mechanisms & Trade-offs

- **Single Master + Chunkservers (Control Plane vs. Data Plane):**
  - Files are split into **64 MB chunks** replicated 3x across **Chunkservers**.
  - A single **Master** holds all namespace metadata and chunk locations **in RAM** (`~64 bytes` per chunk), persisted via an operation log (`WAL` + checkpoints).
  - **Crucial Scaling Rule:** Clients ask the Master *only* where chunks live, cache the answer, and stream multi-MB data **directly** between client and Chunkservers—the Master is never on the data path!
- **Pipelined Replication & Leases:**
  - Data pushes linearly along the closest network topology (`Client → Replica A → Replica B → Replica C`), saturating each NIC sequentially.
  - The Master grants a 60-second **Lease** to one replica (Primary) to serialize concurrent mutations.
- **Record Append & Relaxed Consistency:**
  - Atomic `record_append` lets many MapReduce workers append to the same file concurrently: the Primary picks the offset, and failures can leave **duplicate/padded regions** (relaxed consistency: *defined* vs. *consistent*).

---

## 3. Production Failure Modes & Subtle Gotchas

- **Millions of Small Files Exhaust Master RAM:** GFS was designed for large files; storing 1 billion tiny 1 KB files blows up the Master's in-memory metadata (later solved by Colossus distributed metadata).
- **Master Failover & Lease Expiry:** Changing a primary requires waiting out the old lease timeout—otherwise two chunkservers could accept conflicting mutation orders.
- **Duplicate Appends:** Clients reading GFS logs must handle duplicate records via checksums and unique IDs.

---

## 4. Engineer's Takeaway
> Separate the lightweight **control plane** (metadata in RAM) from the heavy **data plane** (direct client-to-storage streaming), and design every component assuming daily hardware crashes are normal.
