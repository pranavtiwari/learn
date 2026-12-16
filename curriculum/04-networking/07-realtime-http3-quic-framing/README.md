# Lesson 04-07: Real-Time Protocols & HTTP/3: WebSockets, SSE and QUIC Streams

**Track:** `04-networking` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min

> Reference: [Latency Numbers Reference](../../../guides/latency-numbers.md) · [End-to-End Arguments](../../../papers/end-to-end-arguments.md)

---

## 1. Why This Matters

Standard HTTP request-response works well when clients initiate every interaction, but collapses under real-time workloads: collaborative editors, live telemetry dashboards, LLM token streaming, and multiplayer state sync. Early workarounds like short polling waste round-trips and header bandwidth on empty responses, while HTTP long polling still forces request re-establishment after every message. Production systems rely on three complementary mechanisms:

1. **WebSockets (RFC 6455):** Upgrades a single HTTP/1.1 TCP connection into a bidirectional, message-framed full-duplex channel with minimal per-frame overhead (2–14 bytes) and explicit control frames (`Ping`, `Pong`, `Close`).
2. **Server-Sent Events (SSE):** Keeps server-to-client push simple over plain HTTP responses (`text/event-stream`) using newline-delimited blocks (`id:`, `event:`, `data:`, `retry:`), built-in cursor resumption (`Last-Event-ID`), and comment heartbeats—the workhorse behind modern AI token streaming.
3. **HTTP/3 & QUIC Independent Streams (RFC 9000 / RFC 9114):** Moves multiplexing onto UDP so each logical stream maintains its own sequence space and reassembly buffer. Even HTTP/2 (Lesson `04-05`) suffers from **TCP-level head-of-line (HoL) blocking**: if one TCP segment carrying Stream 1's bytes is lost, the kernel stalls delivery of Stream 2 and Stream 3 until that segment is retransmitted. QUIC isolates packet loss to the affected stream only.

Understanding the exact wire framing, security invariants (client masking against proxy cache poisoning), and stream-reassembly boundaries lets you debug stuck streams, proxy disconnects, and tail-latency spikes from first principles.

---

## 2. Core Mental Model

### 2.1 WebSocket Opening Handshake & RFC 6455 Wire Frame

A WebSocket session begins as an HTTP/1.1 `GET` request carrying `Upgrade: websocket`, `Connection: Upgrade`, `Sec-WebSocket-Version: 13`, and a base64-encoded 16-byte random nonce in `Sec-WebSocket-Key`. The server proves it speaks RFC 6455—rather than echoing arbitrary HTTP headers—by concatenating the fixed GUID `258EAFA5-E914-47DA-95CA-C5AB0DC85B11`, hashing with SHA-1, base64-encoding the 20-byte digest into `Sec-WebSocket-Accept`, and replying with `HTTP/1.1 101 Switching Protocols`.

Once upgraded, both peers exchange binary frames instead of HTTP text:

```text
 0                   1                   2                   3
 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
+-+-+-+-+-------+-+-------------+-------------------------------+
|F|R|R|R| opcode|M| Payload len |    Extended payload length    |
|I|S|S|S|  (4)  |A|     (7)     |             (16/64)           |
|N|V|V|V|       |S|             |   (if payload len==126/127)   |
| |1|2|3|       |K|             |                               |
+-+-+-+-+-------+-+-------------+-------------------------------+
|     Masking-key (0 or 4 bytes, present if MASK == 1)          |
+---------------------------------------------------------------+
|                   Payload Data (XORed if MASK == 1)           |
+---------------------------------------------------------------+
```

Key protocol rules enforced by `WriteFrame` and `ReadFrame`:
- **Asymmetric masking:** Client-to-server frames **must** set `MASK=1` and XOR `payload[i]` with `maskKey[i%4]` to prevent broken transparent proxies from misinterpreting attacker-controlled WebSocket payloads as pipelined HTTP responses. Server-to-client frames **must** set `MASK=0`.
- **Variable length encoding:** `0..125` fits directly in the 7-bit length field; `126` precedes a 2-byte big-endian `uint16`; `127` precedes an 8-byte big-endian `uint64` whose most-significant bit must be `0`.
- **Fragmentation & interleaved control frames:** A multi-frame message starts with `OpText` (`0x1`) or `OpBinary` (`0x2`) with `FIN=0`, continues with `OpContinuation` (`0x0`, `FIN=0`), and ends with `OpContinuation` (`FIN=1`). Control frames (`OpClose=0x8`, `OpPing=0x9`, `OpPong=0xA`) must always have `FIN=1`, payload `<= 125` bytes, and may arrive *in the middle* of a fragmented data message without disturbing reassembly.

### 2.2 Server-Sent Events (SSE) Stream Grammar

SSE encodes unidirectional messages over UTF-8 text blocks separated by a blank line (`\n\n` or `\r\n\r\n`):

```text
id: 42\n
event: token\n
retry: 3000\n
data: {"delta": "hello"}\n
data: {"delta": " world"}\n
\n                               <-- blank line dispatches event (Data joined with "\n")
: heartbeat\n\n                  <-- comment line starting with ':' keeps proxies alive; skipped by decoder
```

- **Defaults & statefulness:** If `event:` is omitted, the event type defaults to `"message"`. Both `id:` (provided it contains no NUL `\x00`) and non-negative integer `retry:` update persistent decoder state (`LastID()`, `Retry()`) for automatic client reconnection.
- **Tolerant parsing:** Unknown field names and malformed `retry:` values are ignored rather than crashing the stream, and a trailing single space after `:` (`data: foo` → `"foo"`) is stripped once.

### 2.3 QUIC Independent Streams vs. TCP Head-of-Line Blocking

Compare how HTTP/2 over TCP and HTTP/3 over QUIC deliver three multiplexed streams when packet `Seq=0` of Stream 1 drops:

```text
HTTP/2 over TCP (single ordered byte stream):
  Wire:    [S1:0 LOST] [S2:0] [S3:0] [S1:1] [S2:1]
  Kernel:  stalls at S1:0 ──► S2 and S3 buffered in kernel, blocked from app!

HTTP/3 over QUIC (independent per-stream offsets):
  Wire:    [S1:0 LOST] [S2:0] [S3:0] [S1:1] [S2:1]
  S1 buf:  [ _ ] [S1:1]   ──► ReadStream(1) = ""   (waits for S1:0 retransmit)
  S2 buf:  [S2:0] [S2:1]  ──► ReadStream(2) = full payload, StreamComplete(2)=true
  S3 buf:  [S3:0]         ──► ReadStream(3) = full payload, StreamComplete(3)=true
```

Each `StreamID` owns an independent contiguous prefix cursor (`next`), out-of-order buffer map, and `FIN` boundary. A gap in Stream 1 keeps `StreamComplete(1) == false` and populates `MissingSeqs(1)` while Stream 2 and Stream 3 finish at full speed.

### 2.4 Failure Modes & Edge Cases

- **Protocol & framing violations:** `ReadFrame` must reject set `RSV1..RSV3` bits, reserved opcodes (`0x3..0x7`, `0xB..0xF`), `64`-bit lengths with MSB set, payloads exceeding `MaxFramePayload` (`1 MiB`) with `ErrFrameTooLarge`, mismatched `MASK` bit direction, fragmented control frames, or control payloads `> 125` bytes with `ErrProtocol`.
- **Fragmentation state errors:** `AssembleMessage` and `WSConn.ReadMessage` must return `ErrProtocol` on an orphan `OpContinuation`, a new `OpText`/`OpBinary` before `FIN=1`, or `OpClose` mid-fragment, and `ErrIncompleteFragment` if input ends mid-message. `WSConn.ReadMessage` automatically replies `WritePong` on `OpPing` and silently discards `OpPong`.
- **SSE validation:** `EncodeSSE` rejects `ID` containing `\r`, `\n`, or `\x00`, `Event` containing `\r` or `\n`, and negative `Retry` when `RetrySet` is true. Empty data blocks with no `id`/`event`/`retry` still emit `data: \n\n` so empty events are not lost as comments.
- **QUIC reassembler boundaries:** Tolerate duplicate packets (`Seq < next` or already buffered), out-of-order `FIN` arrival before earlier packets, empty payloads (`SplitStream` with `len(data)==0` emits a single `FIN=true` packet), and reject negative `Seq` or `chunk <= 0`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 04-07
```

Open `work/04-07/realtime.go` and implement the three subsystems matching the starter API:

1. **WebSocket Framing & Handshake:**
   - `ComputeAcceptKey(key string) string`, `HeaderContainsToken(value, token string) bool`, `ValidateHandshake(headers map[string]string) error`, `BuildHandshakeResponse(key string) []byte`.
   - `WriteFrame(w io.Writer, fin bool, opcode byte, payload []byte, mask bool, maskKey [4]byte) error` & `ReadFrame(r io.Reader, expectMasked bool) (Frame, error)`.
   - `AssembleMessage(frames []Frame) (byte, []byte, error)` — reassembles fragmented messages while skipping interleaved `OpPing`/`OpPong` frames.
   - `ServeWebSocket(conn net.Conn) (*WSConn, error)`, `DialWebSocket(conn net.Conn, key string, maskKey [4]byte) (*WSConn, error)`, and `(*WSConn)` methods `ReadMessage()`, `WriteMessage(opcode, payload)`, `WritePing(payload)`, `WritePong(payload)`, `WriteClose(payload)`, `Close()`.
2. **Server-Sent Events Codec:**
   - `EncodeSSE(w io.Writer, ev SSEEvent) error` & `EncodeHeartbeat(w io.Writer) error`.
   - `NewSSEDecoder(r io.Reader) *SSEDecoder`, `(*SSEDecoder) Next() (SSEEvent, error)`, `LastID() string`, `Retry() int`.
3. **QUIC-Style Independent Stream Multiplexer:**
   - `SplitStream(streamID uint64, data []byte, chunk int) ([]Packet, error)`.
   - `NewReassembler() *Reassembler`, `Receive(p Packet) error`, `ReadStream(id uint64) []byte`, `StreamComplete(id uint64) bool`, `MissingSeqs(id uint64) []int` (must be concurrency-safe).
   - `NewLossyChannel(seed int64, dropRate float64) *LossyChannel`, `Send(p Packet) bool`, `SendAll(pkts []Packet) []Packet`, `Dropped() []Packet`.
   - `SimulateStreams(streams map[uint64][]byte, chunk int, drop func(Packet) bool) (map[uint64][]byte, map[uint64]bool, error)` — interleaves streams round-robin by `Seq` and feeds surviving packets to a `Reassembler`.

Run the automated test suite and benchmarks:
```bash
./learn test 04-07
./learn bench 04-07
```

---

## 4. Further Reading

- RFC 6455 (*The WebSocket Protocol*) — opening handshake, masking rationale, framing, and control frame semantics.
- WHATWG HTML Living Standard, Section 9.2 (*Server-Sent Events*) — event-stream grammar, `Last-Event-ID`, and retry rules.
- RFC 9000 (*QUIC: A UDP-Based Multiplexed and Secure Transport*) & RFC 9114 (*HTTP/3*) — independent streams and eliminating TCP head-of-line blocking.
- [Paper Distillation: *End-to-End Arguments in System Design*](../../../papers/end-to-end-arguments.md) & [Latency Numbers Reference](../../../guides/latency-numbers.md).
