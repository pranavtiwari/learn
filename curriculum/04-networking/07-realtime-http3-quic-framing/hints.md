# Hints for 04-07: Real-Time Protocols & HTTP/3: WebSockets, SSE and QUIC Streams

## Level 1 — WebSocket Handshake, Masking & SSE Block Structure
- **Handshake:** Concatenate the client's `Sec-WebSocket-Key` with `wsGUID` (`258EAFA5-E914-47DA-95CA-C5AB0DC85B11`), compute `sha1.Sum(...)`, and base64-encode the 20-byte digest. Validate `Upgrade: websocket` and `Connection: upgrade` with comma-separated case-insensitive token matching, `Sec-WebSocket-Version == "13"`, and ensure the decoded `Sec-WebSocket-Key` is exactly 16 bytes.
- **Masking:** Clients always mask (`mask=true`); servers never mask (`mask=false`). Each payload byte `i` is XORed with `maskKey[i % 4]`.
- **SSE:** Events are line-oriented blocks terminated by a blank line (`""` after stripping trailing `\r\n`). Lines starting with `:` are comments/heartbeats—skip them and keep reading. Track `lastID` and `retry` on `SSEDecoder` across events.

## Level 2 — Frame Header Parsing, Fragmentation & Per-Stream Buffers
- **WebSocket header:** Byte 0 encodes `FIN` (`0x80`), `RSV1..3` (`0x70`, must be `0`), and `opcode` (`0x0F`). Byte 1 encodes `MASK` (`0x80`) and 7-bit length:
  - `< 126`: length is that 7-bit value.
  - `126`: read 2-byte big-endian `uint16`.
  - `127`: read 8-byte big-endian `uint64` (reject if MSB `0x80` on first byte is set).
  Validate `length <= MaxFramePayload`, control-frame `FIN == true`, and control-frame `length <= 125` before allocating `Payload`.
- **Message reassembly:** Track `started bool`, `opcode byte`, and `out []byte`. Skip `OpPing`/`OpPong` inside `AssembleMessage` (or auto-reply `WritePong` on `OpPing` inside `WSConn.ReadMessage`). Start on `OpText`/`OpBinary`, append on `OpContinuation`, and return when `FIN` is true.
- **QUIC Reassembler:** Keep `map[uint64]*streamState` guarded by a `sync.Mutex`. Per stream, maintain `next int`, `buffered map[int][]byte`, `delivered []byte`, `hasFIN bool`, `finSeq int`, and `maxSeq int`. On `Receive`, store `p.Payload` if `p.Seq >= st.next` and advance `st.next` in a loop while `st.buffered[st.next]` exists.

## Level 3 — Subtle Edge Cases & Round-Robin Simulation
- **WebSocket pitfalls:** Reject `WSConn.WriteMessage` for non-data opcodes (e.g., `OpPing`). When `ReadMessage` sees `OpClose` while `started == true`, return `ErrProtocol`. Clone/allocate fresh payload buffers per frame so callers never alias shared scratch slices.
- **SSE pitfalls:** In `EncodeSSE`, if `ev.Data == ""` and no `ID`/`Event`/`RetrySet` were provided, still emit `"data: \n\n"` so the block isn't blank. In `SSEDecoder.Next`, ignore `id:` values containing `\x00` and non-integer or negative `retry:` values; strip at most one leading space after `:` (`strings.TrimPrefix(value, " ")`); return `io.EOF` when EOF is hit with no pending fields.
- **QUIC pitfalls:** `SplitStream` on empty `data` (`len(data) == 0`) must return one packet `{StreamID: streamID, Seq: 0, Offset: 0, Payload: []byte{}, FIN: true}`. In `MissingSeqs(id)`, scan from `st.next` up to `max(st.maxSeq, st.finSeq)` and include every `s` missing from `st.buffered`. In `SimulateStreams`, sort stream IDs deterministically and interleave round-robin by `seq = 0 .. maxSeq` across all streams before calling `ra.Receive`.
