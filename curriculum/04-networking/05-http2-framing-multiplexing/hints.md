# Hints for 04-05: HTTP/2 Framing, Multiplexing & Flow Control

## Level 1 — Encoding & Decoding the 9-Byte Frame Header
Pack `Length` (24-bit big-endian) into bytes `0..2`:
```go
var hdr [9]byte
n := len(f.Payload)
hdr[0] = byte(n >> 16)
hdr[1] = byte(n >> 8)
hdr[2] = byte(n)
hdr[3] = f.Header.Type
hdr[4] = f.Header.Flags
binary.BigEndian.PutUint32(hdr[5:9], f.Header.StreamID&0x7FFFFFFF)
```
When reading, use `io.ReadFull(r, hdr[:])`, compute `length := int(hdr[0])<<16 | int(hdr[1])<<8 | int(hdr[2])`, allocate `payload := make([]byte, length)`, and `io.ReadFull(r, payload)`.

## Level 2 — Keeping Sender & Receiver HPACK Tables Synchronized
Both `Encode` and `Decode` must mutate their dynamic tables in the **exact same order**:
- On `Encode`: if `(k, v)` is found at `idx`, emit `[0x01, hi, lo]`. Otherwise emit `[0x00, ...]` and prepend `(k, v)` (evicting the tail if `len > maxEntries`).
- On `Decode`: if tag is `0x01`, look up `table[idx]`; if tag is `0x00`, decode `(k, v)` and prepend `(k, v)` to the table using the exact same eviction cap!

## Level 3 — Deadlock-Free Flow Control & Concurrent `NextFrame`
Guard `Conn` state (windows, `streamWin` map) with a `sync.Mutex`, while using a separate `writeMu sync.Mutex` (or acquiring `stateMu` only around map reads/updates, NOT while blocking on `io.ReadFull` inside `NextFrame()`!).
If `NextFrame()` held `mu` while blocked in `ReadFrame()`, another goroutine calling `SendData` or `SendWindowUpdate` on the same `Conn` would deadlock!
