# Lesson 05-03: LSM-Trees, Memtables & SSTables

**Track:** `05-storage-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 105 min

> Reference: Pair this lesson with [The Log-Structured Merge-Tree (LSM-Tree)](../../../papers/lsm-tree.md) and [Bigtable](../../../papers/bigtable.md).

---

## 1. Why This Matters

Bitcask (`05-02`) gives fast sequential writes and single-seek reads, but it breaks down under two common demands: **datasets whose key sets exceed available RAM**, and **ordered range scans** (`Scan("user:100", "user:200")`). Traditional B+Trees handle both, yet random updates force 4 KB–16 KB pages to be read, dirtied, and rewritten across disk, amplifying I/O under write-heavy workloads.

**Log-Structured Merge-Trees (LSM-Trees)**—the engine inside RocksDB, LevelDB, Cassandra, CockroachDB (Pebble), and InfluxDB—resolve this tension by keeping **both** memory and disk strictly sorted and append-only. Writes append to a crash-safe WAL and an in-memory **Memtable**, flush sequentially as immutable **Sorted String Tables (SSTables)**, and merge asynchronously in the background via **compaction**.

Building an LSM-Tree from scratch forces you to master the **RUM (Read, Update, Memory) trade-off**: how SkipLists keep writes sorted in RAM, how Bloom filters and sparse indexes tame read amplification across immutable files, and why tombstones and newest-wins resolution are essential to correctness.

---

## 2. Core Mental Model

### Write Path: WAL + SkipList Memtable

Every `Put(key, value)` or `Delete(key)` enters the engine through two steps:

```text
Write (Put / Delete tombstone)
   ├──> 1. Append CRC32-framed record to wal.log and Sync() for durability
   └──> 2. Insert into sorted in-memory SkipList Memtable (O(log N))
              │ (when memtable.size >= Options.MemtableLimit)
              ▼
       Flush sorted entries to immutable sst-XXXXXX-L0.db + truncate wal.log
              │ (when L0 count >= Options.Level0Trigger, or explicit Compact())
              ▼
       K-Way Merge-Sort Compaction -> single clean L1 SSTable (purges old versions & tombstones)
```

On disk, `wal.log` frames each mutation with a 13-byte header (`[CRC32 (4B) | Flags (1B) | KeyLen (4B) | ValLen (4B) | Key | Value]`). Because the SkipList maintains keys in sorted order in RAM, flushing a Memtable requires **zero extra sorting**: a linear walk over level-0 pointers writes keys sequentially into a new `sst-XXXXXX-L0.db` file via `.tmp` + `Sync` + atomic `os.Rename`, then truncates `wal.log` back to zero.

### SSTable Binary Layout, Sparse Index & Bloom Filters

Each SSTable is self-describing and laid out so metadata can be loaded at `Open` without scanning the data block:

```text
+-----------------------------------+
| Data Block (sorted records)       |  [Flags(1B)|KeyLen(4B)|ValLen(4B)|Key|Value]...
+-----------------------------------+  <-- dataEnd
| Sparse Index (every 8th record)   |  [Count(4B)] [KeyLen(4B)|Key|Offset(8B)]...
+-----------------------------------+  <-- indexOffset
| Bloom Filter                      |  [m(8B)|ByteLen(4B)|BitsetBytes...]
+-----------------------------------+  <-- bloomOffset
| Range Metadata                    |  [MinLen(4B)|MinKey|MaxLen(4B)|MaxKey]
+-----------------------------------+  <-- metaOffset
| Fixed Footer (36 bytes)           |  [dataEnd|indexOff|bloomOff|metaOff|Magic "LSM1"]
+-----------------------------------+
```

When `Get(key)` inspects an SSTable, it avoids unnecessary disk I/O through three fast filters in RAM:
1. **Min/Max Key Bounds:** If `key < minKey || key > maxKey`, skip the file immediately.
2. **Bloom Filter:** Double-hashing (`v1 + i*v2 mod m`, 4 probes, ~10 bits/key) rejects absent keys with zero false negatives; if any bit is `0`, the key is guaranteed absent.
3. **Sparse Index Binary Search:** Binary-search the in-memory sparse index (`sparseStride = 8`) for the largest indexed key `<= key`, seek once to its file `offset`, and scan forward sequentially until `rec.key >= key`.

### Worked Read & Scan Trace (Newest-Wins Resolution)

Because SSTables are immutable, updates and deletes never modify old files in place. Suppose key `"k"` has three records across the engine:

```text
1. Memtable:          (absent)
2. sst-000003-L0.db:  "k" -> TOMBSTONE        (newest SSTable)
3. sst-000002-L0.db:  "k" -> "v2"
4. sst-000001-L1.db:  "k" -> "v1"             (oldest SSTable)
```

- **`Get("k")`:** Searches Memtable first, then `db.tables` from **newest to oldest** (`id` descending). The first hit is in `sst-000003-L0.db`, which is a tombstone—so `Get` stops immediately and returns `ErrKeyNotFound` without ever reading `L1`.
- **`Scan(start, end)`:** Cannot stop at the first hit because every file may contribute distinct keys in `[start, end)`. Instead, `Scan` iterates SSTables **oldest to newest** (then the Memtable last), recording each key into a map so newer entries—including tombstones—overwrite older ones, then sorts surviving non-tombstone keys.

### Compaction & Trade-offs

When `L0` table count reaches `Level0Trigger` (or on `Compact()`), `compactLocked` reads all SSTables oldest-to-newest, resolves the newest record per key, **drops overwritten values and tombstones**, writes one clean `sst-XXXXXX-L1.db` (if any live keys remain), swaps `db.tables`, and unlinks the old SSTable files. Notice that `Compact()` flushes the Memtable first so `sst-L1` captures all pending state cleanly. Compared to B+Trees, LSM-Trees optimize write throughput and compression at the expense of multi-table read fan-out and periodic compaction I/O.

### Failure Modes & Edge Cases

- **Adversarial / truncated WAL tails:** On `Open`, `replayWAL` must validate `kLen + vLen` against remaining `walSize - validOff - 13` **before** allocating a `body` slice—otherwise a corrupt header claiming `0xFFFFFFFF` bytes triggers an OOM panic! Corrupt tails truncate cleanly to `validOff`.
- **Tombstone resurrection:** Never drop tombstones during partial merges that omit older SSTables; tombstones are only safe to purge when compacting down across all existing tables.
- **Empty values vs. tombstones:** `Put("k", []byte{})` is a live key with an empty slice (`Flags = 0`), distinct from `Delete("k")` (`Flags = 1`).
- **Defensive copies & closed DB:** Copy slices on `Put`, `Get`, and `Scan` so caller mutations cannot corrupt Memtable or cached slices. Return an error on `Put`/`Delete`/`Get`/`Scan`/`Compact` after `Close()`, while keeping repeated `Close()` calls idempotent.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 05-03
```

Open `work/05-03/lsm.go` and implement `DB` along with `Options` (`MemtableLimit`, `Level0Trigger`), `Entry` (`Key`, `Value`), and `ErrKeyNotFound`:

1. **`Open(dir string, opts Options) (*DB, error)`** — default `MemtableLimit = 64` and `Level0Trigger = 4` when `<= 0`; load `sst-*-L*.db` files newest-first, validate SSTable footers/bounds, and replay `wal.log` into the SkipList Memtable (truncating any corrupt tail).
2. **`(db *DB) Put(key string, value []byte) error`** — append to WAL + `Sync()`, insert into Memtable, and flush to `L0` (auto-compacting if `L0 >= Level0Trigger`) once `MemtableLimit` is reached.
3. **`(db *DB) Get(key string) ([]byte, error)`** — resolve Memtable then SSTables newest-to-oldest using min/max bounds, Bloom filter, and sparse index; return `ErrKeyNotFound` if missing or tombstoned.
4. **`(db *DB) Delete(key string) error`** — persist a tombstone (`flagTombstone`) to WAL and Memtable, flushing if `MemtableLimit` is reached.
5. **`(db *DB) Scan(start, end string) ([]Entry, error)`** — return sorted live entries in `[start, end)` with newest-wins deduplication and tombstones filtered out.
6. **`(db *DB) Compact() error`** — flush the Memtable and merge all SSTables into a single clean `L1` SSTable, removing old files.
7. **`(db *DB) SSTableCount() int` & `(db *DB) Close() error`** — return active on-disk SSTable count; sync and close the WAL handle cleanly.

Run the automated test suite:
```bash
./learn test 05-03
```

---

## 4. Further Reading
- O'Neil et al., *The Log-Structured Merge-Tree* (1996) — [papers/lsm-tree.md](../../../papers/lsm-tree.md)
- Chang et al., *Bigtable: A Distributed Storage System for Structured Data* (OSDI 2006) — [papers/bigtable.md](../../../papers/bigtable.md)
- Sheehy & Smith, *Bitcask* (for contrast with hash-indexed logs) — [papers/bitcask.md](../../../papers/bitcask.md)
- Google LevelDB Implementation Notes (`doc/impl.md`)
