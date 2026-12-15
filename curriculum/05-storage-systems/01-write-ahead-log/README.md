# Lesson 05-01: Crash-Safe Write-Ahead Log (WAL)

**Track:** `05-storage-systems` | **Difficulty:** L2 (Builder) | **Language:** Go | **Est. Time:** 75 min

---

## 1. Why This Matters

Every durable database you've ever used—PostgreSQL, SQLite, RocksDB, Kafka, etcd—starts with one primitive: an **append-only Write-Ahead Log (WAL)**.

Why? Two hardware realities (Jeff Dean's latency rules):
1. **Sequential disk writes are orders of magnitude faster than random writes** (updating B-tree pages scattered across a disk requires random I/O, whereas appending to a log is sequential).
2. **Power can fail at any byte.** If a process crashes halfway through writing a record, the file ends with a **torn write** (partial bytes) or corrupted tail.

A WAL guarantees **Durability** and **Atomicity**:
- Before acknowledging a write, append a framed, checksummed record to the log and call `fsync`.
- On restart after a crash, replay every valid record in order, detect any truncated or checksum-failing tail, and truncate the log back to the last valid offset so future appends start cleanly!

---

## 2. Binary Record Format

Every record written to disk has an 8-byte header followed by the payload:

```text
+--------------------+--------------------+---------------------------+
| Length (uint32 BE) | CRC32  (uint32 BE) | Payload (Length bytes)    |
|      4 bytes       |      4 bytes       |        N bytes            |
+--------------------+--------------------+---------------------------+
```

- **Length** (`uint32`, big-endian): byte length of `Payload`.
- **CRC32** (`uint32`, big-endian): IEEE CRC-32 checksum computed over `Payload`.
- **Payload**: arbitrary bytes (may be empty, i.e., `Length == 0`).

### Crash Recovery Rules
When `Recover()` scans the file from offset `0`:
1. If fewer than 8 bytes remain (`io.EOF` at exact boundary → clean end; `io.ErrUnexpectedEOF` → torn header): stop and truncate file to `validOffset`.
2. Read `length` and `expectedCRC`.
3. If fewer than `length` payload bytes remain (torn payload): stop and truncate file to `validOffset`.
4. Compute `crc32.ChecksumIEEE(payload)`. If it does **not** match `expectedCRC` (bit flip or partial overwrite): stop and truncate file to `validOffset`.
5. Otherwise, append `payload` to recovered records, advance `validOffset += 8 + int64(length)`, and continue.
6. Finally, truncate the file to `validOffset` and seek the write cursor to `validOffset` so subsequent `Append` calls don't append after garbage bytes!

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 05-01
```

Open `work/05-01/wal.go` and implement:
1. `Open(path string) (*WAL, error)` — open or create the log file in read/write mode.
2. `(w *WAL) Append(payload []byte) (int64, error)` — write `[length][crc32][payload]` at the end of the log, call `Sync()`, and return the byte offset where the record started.
3. `(w *WAL) Recover() ([][]byte, error)` — scan from offset 0, verify length & CRC32, truncate any corrupt/torn tail back to the last valid offset, and return all valid payloads in order.
4. `(w *WAL) Close() error` — sync and close the underlying file.

Run the automated test suite:
```bash
./learn test 05-01
```

---

## 4. Further Reading
- Martin Kleppmann, *Designing Data-Intensive Applications*, Chapter 3 (Storage and Retrieval)
- SQLite Documentation: [Write-Ahead Logging](https://www.sqlite.org/wal.html)
