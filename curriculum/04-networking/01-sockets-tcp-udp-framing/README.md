# Lesson 04-01: Sockets, TCP/UDP & Length-Prefixed Framing

**Track:** `04-networking` | **Difficulty:** L1 (Foundations) | **Language:** Go | **Est. Time:** 60 min

---

## 1. Why This Matters

TCP promises one thing only: an **ordered, reliable byte stream**. It does *not* preserve message boundaries. If you `Write("hello")` and then `Write("world")`, the receiver's single `Read` may return `"hello"`, `"helloworld"`, or `"h"` followed by `"elloworld"` — the kernel is free to coalesce or split however it likes, and on a real network it will. Every "the server sometimes garbles responses" bug is usually a programmer assuming `Read` == one message. This lesson makes you build the framing layer that turns a byte stream back into messages.

---

## 2. Core Mental Model

### TCP Byte Streams Have No Boundaries

```text
Sender writes:  [he][llo wor][ld]
Receiver reads: could be any split: [h][ell][o][ ][world] ...
```

Two consequences:

1. **Partial reads are normal.** `Read(p)` returns *up to* `len(p)` bytes, however many are currently buffered. Loop until you have what you need.
2. **Partial writes are possible.** `Write(p)` may accept fewer than `len(p)` bytes (e.g. a full socket buffer). Loop over the remainder, and treat a `0, nil` write as `io.ErrShortWrite`.

Go's standard library gives you the loop in one call: **`io.ReadFull(r, buf)`** reads exactly `len(buf)` bytes or fails — `io.EOF` if no bytes were read at all, `io.ErrUnexpectedEOF` if some were read but the stream ended early. On the write side, either loop like `writeAll` or serialize the whole frame into a `bytes.Buffer` first and write that.

#### Deadlines and half-close

A `Read` on an idle connection blocks forever unless you set a deadline (`conn.SetReadDeadline`) — a slow-loris client can otherwise pin a goroutine (and file descriptor) indefinitely. Deadlines surface as `net.Error` values with `Timeout() == true`. TCP also supports **half-close**: `CloseWrite()` (on `*net.TCPConn`) sends FIN so the peer sees EOF after draining buffered data, while your read side stays open — useful for "request complete, now stream me the response until EOF" protocols.

---

### Framing Strategies: Length-Prefix vs Delimiter

Since TCP erases boundaries, your protocol must re-create them:

| | Length-prefixed | Delimiter (e.g. `\n`) |
|---|---|---|
| Wire format | `uint32 BE length ‖ payload` | `payload ‖ '\n'` |
| Binary-safe? | Yes — any bytes, including `0x00`/`'\n'` | No — payload must escape/forbid the delimiter |
| Sender cost | Compute length up front | Stream until delimiter seen |
| Receiver cost | Read header, then exactly N bytes | Scan byte-by-byte, buffer until delimiter |
| Failure mode | Corrupt length ⇒ desync until reconnect | Missing delimiter ⇒ unbounded buffering |
| Great for | RPC, binary protocols, HTTP/2 frames | Text protocols: SMTP, Redis (RESP is hybrid), HTTP/1.1 headers |

This lesson implements **both**: a 4-byte big-endian length prefix codec, plus a newline-delimited line codec with the same safety caps.

#### The max-frame cap is a security control

Never allocate based on an untrusted length header before validating it. A header claiming `4 GiB` from a 10-byte client is a one-packet denial of service if you `make([]byte, n)` first. Rule: **check `n > MaxFrameSize` (here 1 MiB) before allocating**, and reject on the write side *before writing anything*, so an oversize payload never leaves a half-frame poisoning the stream.

#### UDP: boundaries for free, reliability not included

UDP (`net.ListenPacket` / `net.Dial`) is **datagram-oriented**: one `Write` = one `Read` on the other side, boundaries intact, no reassembly needed. The trade-offs move elsewhere: datagrams can be **lost, duplicated, reordered**, and are capped (~64 KiB, practically ~1500 bytes unfragmented). UDP fits when freshness beats completeness (DNS, QUIC, game state, metrics); TCP fits when every byte must arrive in order. The framing code you write for TCP is unnecessary on UDP — but the *max-size discipline* still applies.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 04-01
```

Open `work/04-01/framing.go` and implement (package `framing`, stdlib only):

1. `WriteFrame(w io.Writer, payload []byte) error` — reject `len(payload) > MaxFrameSize` with `ErrFrameTooLarge` **without writing anything**; otherwise write a 4-byte big-endian length + payload, handling partial writes.
2. `ReadFrame(r io.Reader) ([]byte, error)` — `io.ReadFull` the 4-byte header: clean EOF ⇒ `io.EOF`, partial header ⇒ `io.ErrUnexpectedEOF`, length `> MaxFrameSize` ⇒ `ErrFrameTooLarge` (before allocating); then `io.ReadFull` the payload (a truncated payload is `io.ErrUnexpectedEOF`). Zero-length payload ⇒ empty result, no error.
3. `WriteLine(w io.Writer, msg string) error` — reject embedded `'\n'`/`'\r'` with `ErrInvalidMessage`; reject oversize with `ErrLineTooLong`; else write `msg + "\n"`.
4. `ReadLine(r *bufio.Reader, maxLen int) (string, error)` — accumulate until `'\n'`, strip `'\n'` and an optional `'\r'`; `maxLen <= 0` means `MaxFrameSize`; exceeding `maxLen` (newline excluded) ⇒ `ErrLineTooLong`; EOF with nothing read ⇒ `"", io.EOF`; EOF mid-line ⇒ partial string + `io.ErrUnexpectedEOF`.
5. `FrameConn` — `NewFrameConn(c net.Conn)`, `Send`, `Receive`, `SetDeadline`/`SetReadDeadline`/`SetWriteDeadline`, `Close`, `LocalAddr`/`RemoteAddr` pass-throughs.
6. `ServeEcho(ln net.Listener) error` — accept loop, one goroutine per connection echoing each frame back until the client goes away; when `ln` is closed, return `nil`.

Declare `MaxFrameSize = 1 << 20` and sentinel errors `ErrFrameTooLarge`, `ErrLineTooLong`, `ErrInvalidMessage` with `errors.New` so callers can use `errors.Is`.

Run the automated test suite:

```bash
./learn test 04-01
```

Tests cover byte-at-a-time fragmentation over `net.Pipe`, oversize headers with no body, truncated streams, CRLF handling, deadline timeouts, and 8 concurrent TCP clients × 20 echoed frames against `ServeEcho` on a real loopback listener.

---

## 4. Further Reading

- Go `net` package — `Conn`, deadlines, `TCPConn.CloseWrite`: <https://pkg.go.dev/net>
- `io.ReadFull` — the exact-EOF vs unexpected-EOF contract: <https://pkg.go.dev/io#ReadFull>
- RFC 9293, *Transmission Control Protocol*: <https://www.rfc-editor.org/rfc/rfc9293>
- RFC 768, *User Datagram Protocol*: <https://www.rfc-editor.org/rfc/rfc768>
- W. Richard Stevens, *UNIX Network Programming* — the classic treatment of stream vs datagram semantics and partial I/O.
