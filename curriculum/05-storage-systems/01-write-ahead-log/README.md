# Lesson 05-01: Crash-Safe Write-Ahead Log (WAL)

**Track:** `05-storage-systems` | **Difficulty:** L2 (Builder) | **Language:** Go | **Est. Time:** 75 min

---

## 1. Why This Matters

Every durable database you have ever used—PostgreSQL, SQLite, RocksDB, Kafka, etcd—starts with one foundational primitive: an **append-only Write-Ahead Log (WAL)**. Before a storage engine mutates scattered B+Tree pages or updates in-memory indexes, it appends the mutation to a sequential log on disk and forces the operating system to flush it to non-volatile media.

Two hardware and OS realities explain why WALs are ubiquitous. First, **sequential I/O is dramatically faster than random I/O**: appending bytes to the end of a single file avoids the scattered seeks and read-modify-write cycles of updating 4 KB pages across a file. Second, **power can fail at any byte boundary**: a buffered `Write` only copies bytes into the OS page cache, and even an active disk write can stop halfway through a record, leaving a **torn write** (partial header, truncated payload, or bit-rotted bytes) at the end of the file.

Building a framed, checksummed WAL from first principles forces you to confront the exact boundary between volatile memory and persistent disk. You learn why framing, explicit byte order, checksums, `fsync`, and tail truncation during recovery must work together—because missing any single link turns a crash into silent data corruption or an unrecoverable database.

---

## 2. Core Mental Model

### Framing Records on an Unstructured Byte Stream

A file on disk is just a flat array of bytes with no built-in message boundaries. If you write two payloads `"SET a 1"` and `"DEL b"` back-to-back, a reader on restart cannot tell where the first record ends, whether the second record finished writing, or whether a power brownout flipped a bit in transit.

To turn an unstructured byte stream into a sequence of verifiable records, every record uses a fixed 8-byte big-endian header followed by the payload:

```text
Offset 0             4                    8                       8 + N
+--------------------+--------------------+---------------------------+
| Length (uint32 BE) | CRC32  (uint32 BE) | Payload (Length bytes)    |
|      4 bytes       |      4 bytes       |        N bytes            |
+--------------------+--------------------+---------------------------+
                     |<--- checksummed -->|
```

| Field | Width | Encoding | Purpose |
|---|---:|---|---|
| `Length` | 4 bytes | `uint32` big-endian | Exact byte length `N` of `Payload` (`0` is valid) |
| `CRC32` | 4 bytes | `uint32` big-endian | `crc32.ChecksumIEEE(Payload)` to detect corruption |
| `Payload` | `N` bytes | Raw bytes | Arbitrary caller-supplied record data |

Fixing the header byte order (`binary.BigEndian`) guarantees files remain readable across CPU architectures, and packing `[Length | CRC32 | Payload]` into a single `Write` buffer avoids multiple partial syscalls per record. Note that IEEE CRC-32 detects accidental corruption (torn writes, storage bit flips); it is an integrity check, not a cryptographic MAC against malicious tampering.

### The Write Path & `fsync` Durability Contract

When `Append(payload)` runs, the WAL performs four steps under a mutex:

1. Seek to the end of the file (`io.SeekEnd`) to obtain the record's starting byte `offset`.
2. Encode the 8-byte header and copy `payload` into a single contiguous frame buffer.
3. Write the frame to the file descriptor.
4. Call `file.Sync()` (`fsync`) **before** returning `(offset, nil)` to the caller.

Skipping step 4 is a classic durability bug: `os.File.Write` returns as soon as bytes reach the kernel page cache, which a power loss wipes out. Calling `Sync()` per record trades throughput for strict single-record durability; production databases amortize that `fsync` latency (`~50–500 µs` on NVMe, far slower on spinning disks) using **group commit**, batching multiple concurrent writers into one `Sync()`.

### Worked Crash Recovery Trace

Suppose a WAL contains two valid records (`"commit-1"` and `"commit-2"`, each 8 bytes of payload = 16-byte record), and a third record crashes after writing a fake header (`Length = 100`, `CRC32 = 0xDEADBEEF`) plus only 5 bytes (`"hello"`):

```text
Offset:   0               16              32                     45
File:     [Len=8|CRC|c1]  [Len=8|CRC|c2]  [Len=100|DEADBEEF|hello]
          |<--- 16B --->| |<--- 16B --->| |<--- 8B --->|<-- 5B -->|
                                           ^ torn payload (needs 100B, has 5B)
```

`Recover()` walks sequentially from byte `0` with `validOffset = 0`:

1. **Offset 0:** `io.ReadFull` reads 8-byte header (`length=8`), reads 8-byte payload `"commit-1"`, CRC matches → append `"commit-1"`, `validOffset = 16`.
2. **Offset 16:** Reads header (`length=8`), reads `"commit-2"`, CRC matches → append `"commit-2"`, `validOffset = 32`.
3. **Offset 32:** Reads header (`length=100`, `expectedCRC=0xDEADBEEF`), attempts `io.ReadFull` for 100 payload bytes, hits `io.ErrUnexpectedEOF` after 5 bytes → **stop loop**.
4. **Cleanup:** Call `file.Truncate(32)` to strip the torn tail, then `file.Seek(32, io.SeekStart)` so the next `Append` starts cleanly at offset `32`.

The exact same stop-and-truncate logic applies if a record's full byte count is present on disk but a bit flip causes `crc32.ChecksumIEEE(payload) != expectedCRC`.

### Failure Modes & Edge Cases

- **Clean EOF vs. torn header:** At an exact record boundary, `io.ReadFull(file, header[:])` returns `io.EOF` (0 bytes read)—a clean end of log. Returning `io.ErrUnexpectedEOF` (1–7 bytes read) signals a torn header at the tail and must trigger truncation back to `validOffset`, not an error return.
- **Empty payloads (`len(payload) == 0`):** Valid records can carry zero-length payloads (`Length = 0`, `CRC32 = 0x00000000`). Recovery must still advance `validOffset += 8` and append the empty slice rather than treating `Length == 0` as EOF.
- **Post-recovery appends:** Truncating without seeking—or seeking without truncating—causes subsequent `Append` calls either to write past a hole or leave corrupt tail bytes behind that break the next `Recover()`. Always both `Truncate(validOffset)` and `Seek(validOffset, io.SeekStart)`.
- **Concurrency & idempotent close:** Serialize `Append`, `Recover`, and `Close` with `w.mu`, and guard `Close()` when `w.file == nil` so closing twice is safe.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 05-01
```

Open `work/05-01/wal.go` and implement the `WAL` type (`mu sync.Mutex`, `file *os.File`):

1. **`Open(path string) (*WAL, error)`** — open or create `path` with `os.O_CREATE|os.O_RDWR` and seek to `io.SeekEnd` so immediate appends land at the tail.
2. **`(w *WAL) Append(payload []byte) (int64, error)`** — under `w.mu`, determine the current end offset, write `[length (4B BE) | crc32 (4B BE) | payload]`, call `w.file.Sync()`, and return the record's starting byte offset.
3. **`(w *WAL) Recover() ([][]byte, error)`** — under `w.mu`, seek to offset `0` and scan records sequentially; stop on clean `io.EOF`, torn header/payload, or CRC32 mismatch; `Truncate(validOffset)` and `Seek(validOffset, io.SeekStart)` before returning the recovered payloads in order.
4. **`(w *WAL) Close() error`** — under `w.mu`, sync and close `w.file` (returning `nil` if already closed).

Run the automated test suite:
```bash
./learn test 05-01
```

---

## 4. Further Reading
- Martin Kleppmann, *Designing Data-Intensive Applications*, Chapter 3 (Storage and Retrieval)
- SQLite Documentation: [Write-Ahead Logging](https://www.sqlite.org/wal.html)
- Justin Sheehy & Andy Smith, *Bitcask* (how logs pair with an in-memory index) — [papers/bitcask.md](../../../papers/bitcask.md)
- Jay Kreps et al., *Kafka: a Distributed Messaging System for Log Processing* — [papers/kafka.md](../../../papers/kafka.md)
- Hardware latency numbers (sequential vs. random I/O & `fsync`) — [guides/latency-numbers.md](../../../guides/latency-numbers.md)
