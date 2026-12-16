# Lesson 04-05: HTTP/2 Framing, Multiplexing & Flow Control

**Track:** `04-networking` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

HTTP/1.1 suffers from **application-layer head-of-line (HOL) blocking**: one slow response blocks every request behind it on a TCP connection, forcing browsers to open 6–8 parallel TCP connections per host.

HTTP/2 solves this over **one** connection by splitting everything into tiny, tagged **binary frames** belonging to independent **Stream IDs**, compressing headers with **HPACK**, and enforcing **per-stream and connection-level flow control** so one huge download never starves small RPCs!

---

## 2. Core Mental Models

### 9-Byte RFC 7540 Binary Frame Header
```text
+-----------------------------------------------+
|                 Length (24 bits)              |
+---------------+---------------+---------------+
|   Type (8b)   |   Flags (8b)  |
+-+-------------+---------------+-------------------------------+
|R|                 Stream Identifier (31 bits)                 |
+=+=============================================================+
|                   Frame Payload (Length bytes) ...            |
+---------------------------------------------------------------+
```
- **Length** (`uint24`, big-endian): payload size in bytes (`0..16,777,215`).
- **StreamID** (`uint31`, big-endian; bit 31 reserved `0` via `& 0x7FFFFFFF`): `0` for connection-level frames (`SETTINGS`, `GOAWAY`, connection `WINDOW_UPDATE`), odd IDs (`1, 3, 5...`) for client-initiated streams.

### Window-Based Flow Control
- Both the **connection** (`ConnWindow`) and every active **stream** (`StreamWindow`) start with `initialWindow` bytes (default `65535`).
- Sending a `DATA` frame of `len(payload)` bytes requires `len(payload) <= connSendWin` AND `len(payload) <= streamSendWin[streamID]`—otherwise return `ErrWindowExhausted`!
- Receiving a `WINDOW_UPDATE` (`4`-byte big-endian increment) refills the target stream's window (if `StreamID > 0`) or the connection window (if `StreamID == 0`).

### HPACK-Lite Header Table
Maintain a bounded FIFO dynamic table (`maxEntries`) of `[name, value]` pairs:
- First occurrence of `(name, value)` emits a literal tag `[0x00 | nameLen(2B big-endian) | name | valLen(2B big-endian) | val]` and inserts at index `0` (evicting oldest if full).
- Repeated occurrences emit an indexed tag `[0x01 | index(2B big-endian)]`—shrinking repeated headers like `authorization` or `content-type` down to just 3 bytes!
- `NewConn` initializes its outbound header encoder with an `HPACKTable` capacity of **`64`** entries (so peer decoders should also use `NewHPACKTable(64)`).

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 04-05
```

Open `work/04-05/http2.go` and implement:
1. `WriteFrame(w io.Writer, f Frame) error` & `ReadFrame(r io.Reader) (Frame, error)` — exact 9-byte RFC 7540 framing.
2. `NewHPACKTable(maxEntries int) *HPACKTable`, `Encode(headers [][2]string) []byte`, `Decode(raw []byte) ([][2]string, error)` — symmetric dynamic table compression with bounded FIFO eviction.
3. `NewConn(rwc io.ReadWriteCloser, initialWindow int32) *Conn` (uses an internal `HPACKTable(64)` encoder):
   - `SendHeaders(streamID uint32, headers [][2]string, endStream bool) error` (requires `streamID > 0`)
   - `SendData(streamID uint32, data []byte, endStream bool) error` (requires `streamID > 0`, enforces stream + conn flow-control windows)
   - `SendWindowUpdate(streamID uint32, increment uint32) error` (requires `1 <= increment <= 0x7FFFFFFF`)
   - `SendGoAway(lastStreamID uint32, errCode uint32) error`
   - `NextFrame() (Frame, error)` (handles incoming `WINDOW_UPDATE` automatically to replenish send windows!)
   - `StreamWindow(streamID uint32) int32` & `ConnWindow() int32`.

Run the automated test suite:
```bash
./learn test 04-05
```

---

## 4. Further Reading
- RFC 7540 (HTTP/2) & RFC 7541 (HPACK Header Compression)
- Ilya Grigorik, *High Performance Browser Networking*, Chapter 12 (HTTP/2)
