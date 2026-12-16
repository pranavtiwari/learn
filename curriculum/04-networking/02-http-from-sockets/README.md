# Lesson 04-02: HTTP/1.1 Server from Raw Sockets

**Track:** `04-networking` | **Difficulty:** L2 (Builder) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

HTTP/1.1 is not magic—it is an ASCII text framing protocol layered over a raw TCP byte stream. TCP itself has no concept of a request or message; it only delivers an ordered sequence of bytes. Every web framework, reverse proxy, and API gateway boils down to reading bytes off a socket, locating message boundaries, dispatching to handlers, and serializing framed responses.

When production systems misbehave at the network boundary—connection pool exhaustion leaving sockets in `CLOSE_WAIT`, request smuggling due to mismatched `Content-Length` parsing, or stalled headers starving worker pools—high-level HTTP abstractions hide the root cause. Knowing the exact wire bytes turns opaque proxy errors into straightforward mechanical problems.

Building an HTTP/1.1 server directly on `net.Listener` and `net.Conn` without importing `net/http` forces you to solve every framing, concurrency, and lifecycle question from first principles, tested directly against Go's production `net/http.Client` and raw socket streams.

---

## 2. Core Mental Model

### 2.1 Framing Messages on a Byte Stream

Because TCP is an unframed byte stream, HTTP/1.1 uses explicit delimiters for metadata and an explicit byte count for the payload:

```text
Request Line:   POST /users?role=admin HTTP/1.1\r\n
Headers:        Host: localhost:8080\r\n
                X-Request-Id: abc-123\r\n
                Content-Length: 14\r\n
                Connection: keep-alive\r\n
Blank Line:     \r\n
Body:           {"name":"ada"}
```

| Segment | Delimiter / Length Rule | Parsing Semantics |
|---|---|---|
| Request line | Terminated by `\r\n` | Exactly 3 space-separated tokens: `<METHOD> <TARGET> <PROTO>` |
| Header lines | Each terminated by `\r\n` | Split on first `:` into trimmed key and trimmed value; keys lowercased |
| Header terminator | Empty line `\r\n` | Marks end of headers; everything immediately following belongs to body |
| Message body | `Content-Length: N` | Read *exactly* `N` bytes with `io.ReadFull` (no more, no less) |

Why `io.ReadFull` instead of a single `r.Read`? A single `Read` on a TCP socket or buffered reader only returns whatever bytes are currently buffered in the kernel or `bufio.Reader`. A 4 KB JSON body may arrive across three TCP segments. `io.ReadFull` loops until all `N` bytes arrive or returns an error (`io.EOF` / `io.ErrUnexpectedEOF`) if the peer disconnects mid-body. Crucially, stopping at exactly `N` bytes leaves the next byte in `bufio.Reader` aligned with the start of the *next* pipelined or keep-alive request on the same socket.

### 2.2 Case Normalization, Query Splitting, and Response Serialization

HTTP field names are case-insensitive by specification (RFC 9110). One client sends `Content-Length: 14`, another sends `content-length: 14`, and proxies frequently rewrite casing. Normalizing every header key with `strings.ToLower(strings.TrimSpace(k))` at parse time guarantees every downstream lookup (`headers["content-length"]`, `headers["connection"]`) is uniform and bug-free.

Similarly, the request target (`parts[1]`) combines path and optional query string. Splitting on the first `?` (`strings.Cut(target, "?")`) cleanly separates `/users` (`Path`) from `role=admin` (`Query`) without stripping `?` characters that might appear inside query values.

On the outbound path, `FormatResponse` mirrors the framing contract so the client knows where the response ends:

```text
HTTP/1.1 201 Created\r\n
Content-Length: 14\r\n
Connection: keep-alive\r\n
Content-Type: application/json\r\n
\r\n
{"name":"ada"}
```

Always compute `Content-Length` from `len(resp.Body)` and emit `Connection: keep-alive` or `Connection: close` explicitly based on the connection's persistence decision, skipping any caller-supplied duplicates of those two framing headers so a handler cannot accidentally corrupt framing.

### 2.3 Persistent Connections (Keep-Alive) Loop

Opening a fresh TCP connection requires a 3-way handshake (1 RTT) plus TLS handshake (1–2 RTTs) and forces TCP slow start from a tiny congestion window. Persistent connections amortize those costs across many requests:

```text
net.Listener.Accept() ──► goroutine: handleConn(conn)
                              │
                              ▼
                     ┌─► ParseRequest(bufio.Reader)
                     │        │
                     │   EOF before 1st byte ──► return (clean close)
                     │   malformed request   ──► write 400 + Connection: close ──► return
                     │        │ ok
                     │        ▼
                     │   dispatch(req) ──► 200 / 404 / 405
                     │        │
                     │        ▼
                     │   FormatResponse(resp, keepAlive) ──► conn.Write
                     │        │
                     └────────┴── if keepAlive { loop } else { close conn }
```

The persistence rule depends on protocol version:
- **`HTTP/1.1`:** Persistent by default (`keepAlive = true`) unless the client sends `Connection: close` (case-insensitive).
- **`HTTP/1.0`:** Closes after one request by default unless the client explicitly sends `Connection: keep-alive`.

### 2.4 Routing Semantics: `404` vs. `405`

A subtle API contract in RESTful servers distinguishes an unknown resource from an unsupported verb on a known resource:
1. If `req.Path` has no registered handlers for any method, return **`404 Not Found`**.
2. If `req.Path` is registered for at least one other method (e.g., `POST /echo` exists, client sent `GET /echo`), return **`405 Method Not Allowed`**.
3. If `(req.Path, req.Method)` matches, invoke the registered `HandlerFunc`.

Storing routes as a two-level map `routes[path][method]` guarded by a `sync.RWMutex` makes this check $O(1)$ and safe under concurrent requests while allowing routes to be registered safely.

### 2.5 Trade-offs: Goroutine-per-Connection vs. Event Loop

Spawning one goroutine per accepted `net.Conn` (Go's standard `net/http` model) lets request handlers perform blocking I/O naturally while the Go runtime multiplexes thousands of goroutines onto OS threads via `epoll`/`kqueue`. An event-loop server (like NGINX) avoids per-connection stack memory for tens of thousands of idle keep-alive sockets, at the cost of callback/state-machine complexity in application handlers.

### 2.6 Failure Modes & Edge Cases

- **Clean EOF vs. mid-request EOF:** When `ParseRequest` reads the *first* line and encounters `io.EOF` with zero bytes read (`reqLine == ""`), the client cleanly closed an idle keep-alive socket—return `io.EOF` directly so `handleConn` exits silently without writing a `400` error onto a closed socket. If `io.EOF` happens mid-header or mid-body, return a wrapped error (not raw `io.EOF`).
- **Malformed request lines & headers:** Reject empty request lines, lines without exactly 3 tokens, tokens missing the `HTTP/` prefix, header lines lacking `:`, or empty header names. In `handleConn`, respond with `400 Bad Request` (`Connection: close`) and close the socket immediately so framing cannot desynchronize.
- **Invalid or negative `Content-Length`:** Non-numeric or negative `Content-Length` values must fail parsing (`400 Bad Request`). A `Content-Length: 0` is valid and yields an empty body without calling `io.ReadFull`.
- **Single-buffer pipelining:** Always wrap `net.Conn` in **one** `*bufio.Reader` per connection outside the loop—creating a new `bufio.Reader` per request discards buffered bytes belonging to the next pipelined request.
- **Graceful listener shutdown:** When `Close()` closes the `net.Listener`, `Accept()` unblocks with `net.ErrClosed`. `Serve` must recognize `s.closed` / `net.ErrClosed` and return `nil` rather than a spurious error.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 04-02
```

Open `work/04-02/server.go` and implement (**without** importing `net/http`):

1. **`ParseRequest(r *bufio.Reader) (*Request, error)`** — reads one HTTP/1.1 request: splits `<METHOD> <TARGET> <PROTO>`, separates `Path` and `Query` on `?`, uppercases `Method`, parses headers into lowercased keys, validates `Content-Length` (if present), and reads exact body bytes via `io.ReadFull`. Returns `io.EOF` when the connection closes cleanly before any bytes are read.
2. **`FormatResponse(resp *Response, keepAlive bool) []byte`** — serializes the status line (`HTTP/1.1 <code> <reason>`, defaulting status `0` to `200`), `Content-Length`, `Connection` (`keep-alive` or `close`), custom headers (skipping duplicate `Content-Length` / `Connection`), `\r\n`, and `resp.Body`.
3. **`NewServer() *Server`** — initializes the server's route table and synchronization primitives.
4. **`(s *Server) Handle(method, path string, h HandlerFunc)`** — registers `h` for `(strings.ToUpper(method), path)` safely under lock.
5. **`(s *Server) Serve(ln net.Listener) error`** — records `ln`, accepts connections in a loop, spawns `go s.handleConn(conn)` for each connection, and returns `nil` when closed via `Close()`. Each connection loop runs `ParseRequest` → route dispatch (`404`/`405`/handler) → `FormatResponse` until `io.EOF`, error (`400`), or `!keepAlive`.
6. **`(s *Server) Close() error`** — marks the server closed and closes the underlying `net.Listener`.

Run the automated test suite:
```bash
./learn test 04-02
```

---

## 4. Further Reading

- RFC 9110 (*HTTP Semantics*) & RFC 9112 (*HTTP/1.1*) — authoritative specification of message syntax, persistent connections, and `Content-Length` framing.
- W. Richard Stevens, *UNIX Network Programming, Vol. 1* — TCP byte-stream semantics and socket lifecycle (`CLOSE_WAIT` / `TIME_WAIT`).
- [Production Debugging & Profiling Playbook](../../../guides/debugging-playbook.md) — systematic hypothesis-driven debugging when sockets or latency misbehave in production.
