# Hints for 05-01: Crash-Safe Write-Ahead Log (WAL)

## Level 1 — Framing a Record
Use `encoding/binary` (`binary.BigEndian.PutUint32`) and `hash/crc32` (`crc32.ChecksumIEEE`):
```go
buf := make([]byte, 8+len(payload))
binary.BigEndian.PutUint32(buf[0:4], uint32(len(payload)))
binary.BigEndian.PutUint32(buf[4:8], crc32.ChecksumIEEE(payload))
copy(buf[8:], payload)
```
Writing the entire frame in a single `file.Write(buf)` minimizes partial-write windows, and `file.Sync()` flushes OS page caches to disk.

## Level 2 — Reading & Detecting Torn Writes
In `Recover()`, seek to offset `0` (`w.file.Seek(0, io.SeekStart)`).
Use `io.ReadFull(w.file, header[:])` to read the 8-byte header:
- If `err == io.EOF`, you've cleanly reached the end of the log!
- If `err != nil` (e.g., `io.ErrUnexpectedEOF`), the header was torn — break out of the loop!
Then allocate `payload := make([]byte, length)` and call `io.ReadFull(w.file, payload)`. If `err != nil` or `crc32.ChecksumIEEE(payload) != expectedCRC`, break out of the loop!

## Level 3 — Truncate & Reposition
After the recovery loop finishes with `validOffset`:
```go
if err := w.file.Truncate(validOffset); err != nil {
    return nil, err
}
if _, err := w.file.Seek(validOffset, io.SeekStart); err != nil {
    return nil, err
}
```
Also remember to guard `Append`, `Recover`, and `Close` with a `sync.Mutex` if you want thread-safety, and ensure `Append` seeks to `io.SeekEnd` (or tracks the current offset).
