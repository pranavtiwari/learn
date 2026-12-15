# Hints for 04-01: Sockets, TCP/UDP & Length-Prefixed Framing

## Level 1 — `io.ReadFull` and the Three EOF Cases
Build the frame in a `bytes.Buffer` (4-byte big-endian header via `encoding/binary`, then payload) and loop on short writes. For reading, `io.ReadFull` on the 4-byte header already gives you the right errors: `io.EOF` when zero bytes were read (clean close between frames), `io.ErrUnexpectedEOF` when 1–3 bytes arrived (truncated header). A truncated *payload* where EOF hits before the first payload byte also surfaces as plain `io.EOF` — map that case to `io.ErrUnexpectedEOF`, since the header already promised bytes.

## Level 2 — Cap Before You Allocate, and Lines That Split Across Reads
Check `n > MaxFrameSize` right after decoding the header, *before* `make([]byte, n)` — and on the write side return `ErrFrameTooLarge` before touching `w`, so no half-frame poisons the stream. For `ReadLine`, don't use a single `ReadString`: use `r.ReadSlice('\n')` in a loop, appending each fragment (handling `bufio.ErrBufferFull` for lines longer than the buffer) and checking the accumulated length against `maxLen` every iteration — lines can arrive one byte per `Read`. Strip a trailing `"\n"` then an optional `"\r"` (CRLF).

## Level 3 — Deadlines, FrameConn, and a Clean Echo Shutdown
`FrameConn` is pure delegation: `Send`→`WriteFrame(conn, …)`, `Receive`→`ReadFrame(conn)`, deadline/address methods call the same-named `net.Conn` methods. In `ServeEcho`, spawn `go serveConn(conn)` per accepted connection (`defer conn.Close()`, loop Receive→Send until error). When the listener is closed, `Accept` fails with `net.ErrClosed` — translate exactly that to `return nil` so shutdown is clean; any other accept error is real and should be returned.
