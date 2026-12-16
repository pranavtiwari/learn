# Lesson 04-05: HTTP/2 Framing, Multiplexing & Flow Control

**Track:** `04-networking` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

HTTP/1.1 binds one active request-response exchange to a TCP connection at a time. Even with keep-alive, a single slow database query at the head of the connection blocks every subsequent CSS, JS, or RPC payload waiting behind it—**application-layer head-of-line (HOL) blocking**. To work around it, browsers open 6–8 parallel TCP connections per origin, multiplying TLS handshakes, server file descriptors, and TCP slow-start penalties.

HTTP/2 (RFC 7540) eliminates application-layer HOL blocking by multiplexing dozens of independent logical **streams** over a single TCP connection. Every header block, payload chunk, and control signal is wrapped in a compact **9-byte binary frame** tagged with a 31-bit `StreamID`. Because multiple streams share one socket buffer, HTTP/2 cannot rely solely on TCP flow control: it adds **per-stream and connection-level credit windows** (`WINDOW_UPDATE`) so one bulk upload cannot starve small latency-sensitive RPCs, alongside **HPACK** dynamic-table compression so repetitive ASCII headers stop dominating wire bandwidth.

Implementing the framing layer, dynamic header compressor, and concurrent window accountant from scratch reveals how modern protocols (HTTP/2, gRPC, and QUIC's stream model) multiplex safely without deadlock or data races.

---

## 2. Core Mental Model

### 2.1 The 9-Byte RFC 7540 Binary Frame Header

Every HTTP/2 message on the wire begins with a fixed 9-byte big-endian header followed by `Length` payload bytes:

```text
 0                   1                   2                   3
 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                 Length (24 bits)                              |
+---------------+---------------+---------------+---------------+
|   Type (8b)   |   Flags (8b)  |R|    Stream Identifier (31b)  |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+                             +
|                 Stream Identifier (continued)                 |
+---------------------------------------------------------------+
|                   Frame Payload (Length bytes) ...            |
+---------------------------------------------------------------+
```

| Field | Bits | Encoding | Semantics |
|---|---|---|---|
| `Length` | 24 | Big-endian unsigned (`0..16,777,215`) | Byte length of `Payload` only (excludes the 9-byte header) |
| `Type` | 8 | Byte (`0x0` DATA, `0x1` HEADERS, `0x4` SETTINGS, `0x7` GOAWAY, `0x8` WINDOW_UPDATE) | Determines how `Flags` and `Payload` are interpreted |
| `Flags` | 8 | Bitmask (`FlagEndStream=0x1`, `FlagEndHeaders=0x4`, `FlagAck=0x1`) | Stream lifecycle and frame-specific flags |
| `R` + `StreamID` | 1 + 31 | Big-endian `uint32` masked with `& 0x7FFFFFFF` | `0` for connection-level frames (`SETTINGS`, `GOAWAY`, conn `WINDOW_UPDATE`); non-zero (`1, 3, 5...`) for streams |

Because `Length` sits in the first 3 bytes, `ReadFrame` performs exactly two `io.ReadFull` calls: first 9 bytes for the header, then `Length` bytes for the payload—never scanning for `\r\n` delimiters like HTTP/1.1.

### 2.2 Multiplexed Streams & Two-Level Flow Control

Sharing one TCP socket introduces a new hazard: if Stream 1 sends a 50 MB video upload while Stream 3 sends a 200-byte health check, TCP's single socket buffer treats them identically. HTTP/2 solves this with **credit-based flow control** tracking outbound bytes for both the **connection** (`connWindow`) and **each stream** (`streamWindows[id]`):

```text
Initial state (initialWindow = 100):
  connWindow = 100,  stream[1] = 100,  stream[3] = 100

1. SendData(1, 80B):  connWindow=20,  stream[1]=20, stream[3]=100  (OK)
2. SendData(3, 50B):  50 > connWindow(20) -> ErrWindowExhausted! (windows unchanged)
3. Recv WINDOW_UPDATE(stream=0, inc=100):  connWindow = 120
4. SendData(3, 50B):  connWindow=70,  stream[1]=20, stream[3]=50   (OK)
5. Recv WINDOW_UPDATE(stream=1, inc=50):   connWindow=70, stream[1]=70
```

Key invariants:
- Only `DATA` frames are flow-controlled; `HEADERS`, `SETTINGS`, `WINDOW_UPDATE`, and `GOAWAY` never consume window credits.
- `SendData` checks **both** `len(data) <= connWindow` and `len(data) <= streamWindow` atomically before deducting credits. If `WriteFrame` subsequently fails on the wire, **roll back** the deducted window credits so state never leaks.
- `NextFrame()` inspects incoming `FrameWindowUpdate` frames (4-byte big-endian increment masked with `& 0x7FFFFFFF`): `StreamID == 0` refills `connWindow`; `StreamID > 0` refills `streamWindows[StreamID]`. Valid increments satisfy `1 <= inc` and `currentWindow + inc <= 0x7FFFFFFF` (preventing 31-bit signed overflow).

### 2.3 HPACK-Lite Dynamic Header Compression

HTTP headers repeat across requests on the same connection (`authorization`, `user-agent`, `:authority`). Sending them verbatim wastes bandwidth and fills initial TCP congestion windows. This lesson implements **HPACK-Lite**, a clean subset capturing RFC 7541's stateful dynamic-table mechanism:

```text
Wire entries inside a HEADERS payload:
  Literal (cache miss):  [0x00 | nameLen(uint16 BE) | name | valLen(uint16 BE) | val]
                         ──► inserts (name, val) at index 0; evicts oldest if len > maxEntries
  Indexed (cache hit):   [0x01 | index(uint16 BE)]
                         ──► emits table[index] in just 3 bytes
```

Notice the **symmetric state requirement**: encoder and decoder must start with the same `maxEntries` (`64` in `NewConn`), insert new pairs at index `0` in exact order, and process frames in wire order. Because a malformed `Decode` mid-frame could corrupt future frames on the connection, `Decode` operates on a temporary copy of the table and commits to `t.entries` **only if the entire payload decodes without error**. Similarly, `SendHeaders` snapshots the encoder table and rolls back if `WriteFrame` fails.

### 2.4 Trade-offs: Single Connection vs. TCP-Level HOL Blocking

HTTP/2 solves *application-layer* HOL blocking and trims connection overhead, but all streams still share one kernel TCP receive buffer. If a single TCP packet is lost, the kernel stalls delivery of *all* HTTP/2 streams until that packet is retransmitted—motivating HTTP/3 over QUIC (covered in Lesson 04-06).

### 2.5 Failure Modes & Edge Cases

- **Stream ID validation:** `SendHeaders` and `SendData` must reject `streamID == 0` (after masking `& 0x7FFFFFFF`). Conversely, `SendGoAway` always writes `StreamID: 0` with an 8-byte payload `[lastStreamID(uint32 BE) | errCode(uint32 BE)]`.
- **`WINDOW_UPDATE` bounds:** Both `SendWindowUpdate` and incoming `NextFrame` must reject `increment == 0`, payloads whose length `!= 4`, and increments that would push a window above `0x7FFFFFFF` (`2^31 - 1`).
- **24-bit payload limit:** `WriteFrame` must return an error if `len(f.Payload) > 0xFFFFFF` rather than silently truncating the 24-bit length field.
- **Locking without deadlocks:** `NextFrame()` blocks on `ReadFrame(c.rwc)` waiting for incoming frames. Never hold `writeMu` or `stateMu` across `ReadFrame`, or a blocked reader will deadlock concurrent `SendData` / `SendHeaders` goroutines! Hold `stateMu` only for fast in-memory window/table updates, and `writeMu` only around `WriteFrame`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 04-05
```

Open `work/04-05/http2.go` and implement:

1. **`WriteFrame(w io.Writer, f Frame) error`** & **`ReadFrame(r io.Reader) (Frame, error)`** — validate 24-bit payload length, serialize/parse the 9-byte big-endian RFC 7540 header (masking the reserved MSB of `StreamID`), and read exact payload bytes with `io.ReadFull`.
2. **`NewHPACKTable(maxEntries int) *HPACKTable`**, **`(t *HPACKTable) Encode(headers [][2]string) []byte`**, **`(t *HPACKTable) Decode(raw []byte) ([][2]string, error)`** — bounded FIFO dynamic table (`0x00` literal + insert at index `0`; `0x01` 3-byte indexed lookup) with atomic table update on `Decode` errors.
3. **`NewConn(rwc io.ReadWriteCloser, initialWindow int32) *Conn`** — initializes connection/stream windows (`65535` if `initialWindow <= 0`) and a `64`-entry `HPACKTable`:
   - `SendHeaders(streamID uint32, headers [][2]string, endStream bool) error` — requires `streamID > 0`, sets `FlagEndHeaders` (and `FlagEndStream` if requested), rolls back encoder table on write failure.
   - `SendData(streamID uint32, data []byte, endStream bool) error` — requires `streamID > 0`, enforces both `connWindow` and `streamWindow` (`ErrWindowExhausted`), rolls back credits on write failure.
   - `SendWindowUpdate(streamID uint32, increment uint32) error` — validates `1 <= increment <= 0x7FFFFFFF` and emits 4-byte `WINDOW_UPDATE`.
   - `SendGoAway(lastStreamID uint32, errCode uint32) error` — emits 8-byte `GOAWAY` on stream `0`.
   - `NextFrame() (Frame, error)` — reads next frame and validates/applies incoming `WINDOW_UPDATE` increments without holding locks across blocking I/O.
   - `StreamWindow(streamID uint32) int32` & `ConnWindow() int32` — thread-safe window inspection.

Run the automated test suite:
```bash
./learn test 04-05
```

---

## 4. Further Reading

- RFC 7540 (*Hypertext Transfer Protocol Version 2 (HTTP/2)*) — framing, stream states, and flow-control semantics.
- RFC 7541 (*HPACK: Header Compression for HTTP/2*) — static/dynamic indexing and security considerations (CRIME/BREACH mitigation).
- Ilya Grigorik, *High Performance Browser Networking*, Chapter 12 (HTTP/2) — visual walkthrough of multiplexing and HOL blocking.
