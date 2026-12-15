# Hints for 05-02: Bitcask Key-Value Store with Compaction

## Level 1 — Record Encoding & CRC32
Keep a helper `encodeRecord(flags byte, key string, val []byte) []byte`:
- Header is `13` bytes: `buf[0:4]` CRC32, `buf[4]` flags, `buf[5:9]` `len(key)`, `buf[9:13]` `len(val)`.
- Copy `key` at `buf[13 : 13+len(key)]` and `val` after that.
- Compute `crc := crc32.ChecksumIEEE(buf[4:])` and write it into `buf[0:4]`.

## Level 2 — `Get` via `ReadAt`
Because `keyDir[key]` stores `{offset, size}`, `Get` doesn't need to `Seek` (which avoids mutating the append cursor!):
```go
buf := make([]byte, entry.size)
if _, err := db.file.ReadAt(buf, entry.offset); err != nil {
    return nil, err
}
```
Verify `binary.BigEndian.Uint32(buf[0:4]) == crc32.ChecksumIEEE(buf[4:])`, check `buf[4] == flagPut`, then slice out the value bytes at `buf[13+keyLen : 13+keyLen+valLen]`.

## Level 3 — Safe `Compact()`
Hold `db.mu.Lock()`. Create `tmpPath := filepath.Join(db.dir, "data.log.compact")`.
Iterate over `db.keyDir`, read each live value (using your existing `readValueAt` helper), encode a fresh `flagPut` record, write it to the temp file, and record its new `{offset, size}` in `newDir`.
Then: `tmpFile.Sync()`, `tmpFile.Close()`, `db.file.Close()`, `os.Rename(tmpPath, db.logPath)`, reopen `db.file` with `O_CREATE|O_RDWR`, seek to end, and assign `db.keyDir = newDir`.
