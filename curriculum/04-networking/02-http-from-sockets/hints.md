# Hints for 04-02: HTTP/1.1 Server from Raw Sockets

## Level 1 — Reading Lines & Distinguishing Clean EOF
Use `r.ReadString('\n')` and trim `"\r\n"` with `strings.TrimRight(line, "\r\n")`.
If the very first `ReadString('\n')` on a keep-alive loop returns `io.EOF` with an empty line, the client closed the idle TCP connection cleanly—return `io.EOF` so the connection handler exits without sending a `400 Bad Request`!

## Level 2 — FormatResponse Headers & Status Text
Map status codes (`200: "OK"`, `201: "Created"`, `400: "Bad Request"`, `404: "Not Found"`, `405: "Method Not Allowed"`, `500: "Internal Server Error"`).
Build the response into a `bytes.Buffer`:
```text
HTTP/1.1 200 OK\r\n
Content-Length: <len(resp.Body)>\r\n
Connection: keep-alive\r\n   (or close)
<any custom headers from resp.Headers>\r\n
\r\n
<resp.Body>
```
Skip setting duplicate `content-length` or `connection` if already written.

## Level 3 — Concurrency & Clean Shutdown
Store `ln` on `Server` (under a mutex) so `Close()` closes the listener and waits (or lets `Serve` return `nil` when `errors.Is(err, net.ErrClosed)`).
Spawn one goroutine per accepted connection (`go s.handleConn(conn)`), and `defer conn.Close()` inside `handleConn`.
