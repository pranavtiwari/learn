# Lesson 05-03: LSM-Trees, Memtables & SSTables

**Track:** `05-storage-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 105 min

> Reference: Pair this lesson with [The Log-Structured Merge-Tree (LSM-Tree)](../../../papers/lsm-tree.md) and [Bigtable](../../../papers/bigtable.md).

---

## 1. Why This Matters

RocksDB, LevelDB, Cassandra, CockroachDB (Pebble), and InfluxDB all use **Log-Structured Merge-Trees (LSM-Trees)**. Unlike Bitcask (which requires all keys in RAM and cannot run sorted range scans), an LSM-Tree gives you:
1. **Sequential disk writes** (WAL + immutable SSTable flushes) for massive write throughput.
2. **Sorted range scans** (`Scan(start, end)`) across datasets far larger than RAM.
3. **Fast negative lookups** via per-SSTable **Bloom filters** and sparse block indexes.

---

## 2. Core Mental Model

```text
Write (Put / Delete tombstone)
   ├──> 1. Append to WAL (wal.log) for crash durability
   └──> 2. Insert into sorted in-memory Memtable (SkipList)
              │ (when entries >= MemtableLimit)
              ▼
       Flush to immutable L0 SSTable (sst-000001.db) + reset WAL
              │ (when L0 count >= Level0Trigger, or Compact())
              ▼
       K-Way Merge-Sort Compaction -> L1 SSTable (drops old versions & tombstones!)
```

### Read & Scan Resolution (Newest-Wins!)
1. Check **Memtable** first; if found as live → return value; if found as **tombstone** → return `ErrKeyNotFound` immediately!
2. Search **L0 SSTables** from **newest to oldest** (L0 key ranges overlap), checking each table's **Bloom filter** first before consulting its sparse index and scanning the data block.
3. Search **L1 SSTables** from **newest to oldest** (or by binary-searching non-overlapping key ranges).
4. For `Scan(start, end)` (inclusive start, exclusive end), merge entries across Memtable + all SSTables keeping only the **newest sequence/version** for each key and filtering out tombstones!

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 05-03
```

Open `work/05-03/lsm.go` and implement `DB`:
1. `Open(dir string, opts Options) (*DB, error)` — reload existing SSTables (`L0`/`L1`) and replay `wal.log` into the Memtable.
2. `(db *DB) Put(key string, value []byte) error` — persist to WAL, insert into SkipList Memtable, and flush to a new `L0` SSTable once `MemtableLimit` is reached.
3. `(db *DB) Get(key string) ([]byte, error)` — check Memtable then SSTables newest-to-oldest (using Bloom filter + sparse index); return `ErrKeyNotFound` on missing or tombstoned keys.
4. `(db *DB) Delete(key string) error` — write a tombstone marker to WAL & Memtable (never delete in-place!).
5. `(db *DB) Scan(start, end string) ([]Entry, error)` — return sorted live entries in `[start, end)`.
6. `(db *DB) Compact() error` — k-way merge-sort all SSTables into a clean `L1` SSTable (dropping overwritten versions and tombstones).
7. `(db *DB) SSTableCount() int` & `(db *DB) Close() error`.

Run the automated test suite:
```bash
./learn test 05-03
```

---

## 4. Further Reading
- O'Neil et al., *The Log-Structured Merge-Tree* (1996) — [papers/lsm-tree.md](../../../papers/lsm-tree.md)
- Google LevelDB Implementation Notes (`doc/impl.md`)
