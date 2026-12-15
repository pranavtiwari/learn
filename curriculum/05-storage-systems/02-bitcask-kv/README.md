# Lesson 05-02: Bitcask Key-Value Store with Compaction

**Track:** `05-storage-systems` | **Difficulty:** L2 (Builder) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

In Lesson `05-01`, you built a crash-safe Write-Ahead Log (WAL). Now you'll turn that append-only log into a complete, production-inspired database engine: **Bitcask** (originally built for Riak).

Bitcask's insight is deceptively simple:
- **Writes** are strictly sequential appends to a log file (blazingly fast, zero random disk writes).
- **Reads** take **at most one disk seek** (`O(1)`) because an in-memory hash table—the **KeyDir**—maps every live key to `(offset, recordSize)` on disk!
- **Deletes** append a special **tombstone** record and remove the key from KeyDir.
- **Compaction** periodically rewrites only the *latest live values* into a fresh file and atomically swaps it in, reclaiming all dead space from overwrites and deletes.

---

## 2. Binary Record Format

Each record in `data.log` has a 13-byte header followed by key and value bytes:

```text
+----------+-------+----------+----------+-------------+---------------+
| CRC32    | Flags | KeyLen   | ValLen   | Key         | Value         |
| 4B (BE)  | 1B    | 4B (BE)  | 4B (BE)  | KeyLen bytes| ValLen bytes  |
+----------+-------+----------+----------+-------------+---------------+
|<------------------ CRC32 computed over these bytes ----------------->|
```

- `Flags = 0` → live `Put` record
- `Flags = 1` → `Delete` tombstone (`ValLen = 0`)
- `KeyDir` maps `key -> entry{offset int64, size int64}` (where `offset` is the start of the record in `data.log` and `size = 13 + KeyLen + ValLen`).

### Crash Recovery & Atomic Compaction
- **Startup (`Open`):** Scan `data.log` from byte 0. For each valid record, apply `Put` or `Delete` to `keyDir`. If a torn write or CRC mismatch occurs at the tail, truncate `data.log` back to the last valid offset.
- **Compaction (`Compact`):**
  1. Write every live `(key, value)` currently in `keyDir` to `data.log.compact` and call `Sync()`.
  2. Close `data.log.compact` and `data.log`.
  3. `os.Rename("data.log.compact", "data.log")` — atomic on POSIX filesystems!
  4. Reopen `data.log` and swap `keyDir` with the new offsets.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 05-02
```

Open `work/05-02/bitcask.go` and implement `DB`:
1. `Open(dir string) (*DB, error)` — create `dir` if needed, open/create `data.log`, replay valid records (truncating torn tail), populate `keyDir`.
2. `(db *DB) Put(key string, value []byte) error` — append record (`flags=0`), `Sync()`, update `keyDir`.
3. `(db *DB) Get(key string) ([]byte, error)` — return `ErrKeyNotFound` if absent; otherwise `ReadAt` the record from disk, validate CRC32, and return a copy of the value.
4. `(db *DB) Delete(key string) error` — if key exists, append tombstone (`flags=1`), `Sync()`, delete from `keyDir` (no-op if key doesn't exist).
5. `(db *DB) Compact() error` — rewrite live entries to `data.log.compact`, `Sync()`, atomically rename over `data.log`, reopen file, update `keyDir`.
6. `(db *DB) Keys() []string` — return sorted slice of live keys.
7. `(db *DB) Close() error` — sync and close the file.

Run the automated test suite:
```bash
./learn test 05-02
```

---

## 4. Further Reading
- Justin Sheehy & Andy Smith, *Bitcask: A Log-Structured Hash Table for Fast Key/Value Data* (Basho whitepaper, 2010)
