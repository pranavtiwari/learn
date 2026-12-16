# Lesson 05-02: Bitcask Key-Value Store with Compaction

**Track:** `05-storage-systems` | **Difficulty:** L2 (Builder) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

In Lesson `05-01`, you built a crash-safe Write-Ahead Log (WAL). Now you will turn that append-only log into a complete, production-inspired database engine: **Bitcask**, originally created at Basho Technologies to power Riak.

Classic B+Tree storage engines scatter writes across 4 KB pages on disk, incurring random I/O on updates and multi-page traversals on reads. Bitcask takes a radically simpler approach: **every write is a sequential append to a log file, and every point read takes at most one disk seek** (`O(1)`). It achieves this by pairing the on-disk log (`data.log`) with an in-memory hash table—the **KeyDir**—that maps each live key directly to `(offset, size)` on disk.

Append-only writes introduce an obvious problem: overwriting a key or deleting it never shrinks `data.log`. Left unchecked, dead versions accumulate until disk fills up. Bitcask solves space reclamation with **atomic log compaction**: periodically copying only live entries into a fresh file and swapping it over `data.log` with a POSIX atomic `rename`, giving you firsthand mastery of log-structured storage, tombstones, and crash-safe file replacement.

---

## 2. Core Mental Model

### On-Disk Record Format & In-Memory KeyDir

Every entry written to `data.log` begins with a fixed 13-byte big-endian header followed by variable-length key and value bytes:

```text
Offset: 0          4       5          9          13            13+K
        +----------+-------+----------+----------+-------------+---------------+
        | CRC32    | Flags | KeyLen   | ValLen   | Key         | Value         |
        | 4B (BE)  | 1B    | 4B (BE)  | 4B (BE)  | KeyLen bytes| ValLen bytes  |
        +----------+-------+----------+----------+-------------+---------------+
                   |<----------- CRC32 computed over all these bytes --------->|
```

| Field | Size | Meaning |
|---|---|---|
| `CRC32` | 4 bytes (`uint32` BE) | IEEE CRC-32 over `[Flags | KeyLen | ValLen | Key | Value]` |
| `Flags` | 1 byte | `0` = live `Put` record; `1` = `Delete` tombstone (`ValLen = 0`) |
| `KeyLen` / `ValLen` | 4 bytes each (`uint32` BE) | Byte lengths of `Key` and `Value` |

Notice that unlike Lesson `05-01`, the checksum here covers `Flags`, `KeyLen`, and `ValLen` as well as `Key` and `Value`—catching metadata corruption in the header too. In RAM, `keyDir` (`map[string]dirEntry`) stores `offset` (start of the record in `data.log`) and `size` (`13 + KeyLen + ValLen`) for every live key.

### Write, Read & Tombstone Delete Paths

- **`Put(key, value)`:** Acquires `db.mu.Lock()`, seeks to EOF, appends the framed `flagPut` record, calls `file.Sync()`, and only **after** `Sync` succeeds updates `db.keyDir[key] = dirEntry{offset, size}`.
- **`Get(key)`:** Acquires `db.mu.RLock()`, looks up `entry, ok := db.keyDir[key]`, and returns `ErrKeyNotFound` immediately with zero disk I/O if absent. Otherwise it reads `entry.size` bytes via `file.ReadAt(buf, entry.offset)` (one seek), verifies `CRC32`, and returns a fresh copy of the value slice.
- **`Delete(key)`:** If `key` is not in `keyDir`, returns `nil` (no-op). If present, it **must** append a `flagDelete` tombstone record (`ValLen = 0`) and `Sync()` before removing `key` from `keyDir`. Simply calling `delete(db.keyDir, key)` without writing a tombstone causes a **resurrection bug**: on restart, replaying `data.log` would see the older `Put` record and bring the deleted key back to life.

### Worked Trace: Startup Replay & Atomic Compaction

Suppose a user runs `Put("k1", "v1")`, `Put("k2", "v2")`, `Put("k1", "v1-new")`, and `Delete("k2")`, followed by a crash that leaves 8 garbage bytes at the tail of `data.log`:

```text
data.log on disk:
  off=0   [Put k1="v1"]       -> keyDir["k1"] = {0, 17}
  off=17  [Put k2="v2"]       -> keyDir["k2"] = {17, 17}
  off=34  [Put k1="v1-new"]   -> keyDir["k1"] = {34, 21}   (old v1 is now dead)
  off=55  [Del k2]            -> delete(keyDir, "k2")       (tombstone cancels v2)
  off=70  [8B torn tail]      -> io.ErrUnexpectedEOF -> Truncate(70), Seek(70)
```

On `Open(dir)`, sequential replay reconstructs `keyDir = {"k1": {34, 21}}` and truncates the torn tail. Later, `Compact()` reclaims the dead space from `"v1"` and `"k2"`:

1. Open `data.log.compact` (`O_CREATE|O_WRONLY|O_TRUNC`).
2. Iterate `db.keyDir` (only live keys), read each value from `db.file`, encode a fresh `flagPut` record, write it sequentially to `data.log.compact`, and track new offsets in `newDir`.
3. Call `Sync()` and `Close()` on `data.log.compact`, then close `db.file`.
4. Atomically replace the log with `os.Rename("data.log.compact", "data.log")`.
5. Reopen `data.log` positioned at `io.SeekEnd` and swap `db.keyDir = newDir`.

### Engine Trade-offs

| Property | Bitcask | B+Tree (`05-04`) | LSM-Tree (`05-03`) |
|---|---|---|---|
| Write I/O | Sequential append | Random 4 KB page updates | Sequential WAL + Memtable flush |
| Point Read I/O | 1 disk seek (`O(1)`) | Tree descent (`O(log_B N)`) | Memtable + Bloom + SSTables |
| Sorted Range Scans | Not supported natively | Fast (`NextPageID` leaf scan) | Sorted merge scan |
| RAM Constraint | **All keys + metadata in RAM** | Bounded buffer pool | Only active Memtable + indexes |

### Failure Modes & Edge Cases

- **RAM ceiling & missing range scans:** Because every live key resides in `keyDir`, Bitcask cannot store more keys than RAM holds, and `Keys()` must sort `keyDir` keys in memory.
- **Crash mid-compaction:** Because `data.log` is untouched until `os.Rename`, crashing while writing `data.log.compact` leaves `data.log` intact; `Open` simply ignores the leftover `.compact` file.
- **Corrupt records & unknown flags:** During replay, any truncated header/body, CRC32 mismatch, or unknown `Flags` byte stops replay and truncates the log at the last valid offset.
- **Defensive value copies & closed state:** `Get` must return a newly allocated slice copy (never aliasing internal read buffers), and `Close()` should sync, close `db.file`, and set `db.file = nil` so repeated closes are safe.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 05-02
```

Open `work/05-02/bitcask.go` and implement `DB` (`mu sync.RWMutex`, `dir`, `logPath`, `file`, `keyDir map[string]dirEntry`) and `ErrKeyNotFound`:

1. **`Open(dir string) (*DB, error)`** — create `dir` if missing, open/create `data.log`, replay valid records from byte `0` (applying `flagPut` and `flagDelete` to `keyDir`, truncating any corrupt/torn tail), and leave the cursor at the valid end.
2. **`(db *DB) Put(key string, value []byte) error`** — append a `flagPut` record, `Sync()`, and update `keyDir`.
3. **`(db *DB) Get(key string) ([]byte, error)`** — return `ErrKeyNotFound` if absent from `keyDir`; otherwise `ReadAt` the record, verify CRC32, and return a copy of `value`.
4. **`(db *DB) Delete(key string) error`** — no-op (`nil`) if absent; otherwise append a `flagDelete` tombstone, `Sync()`, and delete from `keyDir`.
5. **`(db *DB) Compact() error`** — write live entries to `data.log.compact`, `Sync()`, atomically rename over `data.log`, reopen `data.log`, and replace `keyDir`.
6. **`(db *DB) Keys() []string`** — return all live keys sorted lexicographically.
7. **`(db *DB) Close() error`** — sync and close the underlying log file safely.

Run the automated test suite:
```bash
./learn test 05-02
```

---

## 4. Further Reading
- Justin Sheehy & Andy Smith, *Bitcask: A Log-Structured Hash Table for Fast Key/Value Data* (Basho whitepaper, 2010) — [papers/bitcask.md](../../../papers/bitcask.md)
- O'Neil et al., *The Log-Structured Merge-Tree* (how LSM-Trees lift Bitcask's RAM and range-scan limits) — [papers/lsm-tree.md](../../../papers/lsm-tree.md)
- Hardware latency numbers (why 1 disk seek + sequential append works) — [guides/latency-numbers.md](../../../guides/latency-numbers.md)
