# Lesson 04-02: HTTP/1.1 Server from Raw Sockets

**Track:** `04-networking` | **Difficulty:** L2 (Builder) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

HTTP isn't magic—it is an ASCII text framing protocol layered over a raw bidirectional TCP byte stream. When you debug reverse proxies, connection pool exhaustion (`CLOSE_WAIT`), or malformed-header smuggling bugs, understanding the exact wire bytes makes every network issue transparent.

In this lesson, you will build a real HTTP/1.1 server **without importing `net/http`**, tested directly against Go's production `net/http.Client` and raw TCP sockets!

---

## 2. HTTP/1.1 Wire Format

```text
Request Line:   GET /users?role=admin HTTP/1.1\r\n
Headers:        Host: localhost:8080\r\n
                Content-Length: 13\r\n
                Connection: keep-alive\r\n
Blank Line:     \r\n
Body:           {"name":"ada"}
```

### Key Rules to Implement
1. **Request Line:** `<METHOD> <TARGET> <PROTO>\r\n`. Split `<TARGET>` on `?` into `Path` and `Query`. Reject malformed request lines or negative/invalid `Content-Length` with an error (`400 Bad Request`).
2. **Headers:** `<Key>: <Value>\r\n` until an empty line `\r\n`. Header names in HTTP are **case-insensitive**—normalize keys to lowercase when populating `Request.Headers`.
3. **Body:** If `content-length` is present and `> 0`, read *exactly* `n` bytes using `io.ReadFull`.
4. **Persistent Connections (Keep-Alive):**
   - In HTTP/1.1, connections default to **keep-alive** unless the client sends `Connection: close` (or uses `HTTP/1.0` without `Connection: keep-alive`).
   - Serve multiple requests in a loop on each accepted `net.Conn` until `io.EOF`, a read error, or `Connection: close`.
5. **Routing Status Codes:**
   - Exact `(method, path)` match → invoke handler.
   - `path` is registered for *other* methods, but not `method` → `405 Method Not Allowed`.
   - `path` not registered at all → `404 Not Found`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 04-02
```

Open `work/04-02/server.go` and implement (**without** importing `net/http`):
1. `ParseRequest(r *bufio.Reader) (*Request, error)`
2. `FormatResponse(resp *Response, keepAlive bool) []byte`
3. `NewServer() *Server`, `(s *Server) Handle(method, path string, h HandlerFunc)`, `(s *Server) Serve(ln net.Listener) error`, and `(s *Server) Close() error`.

Run the automated test suite:
```bash
./learn test 04-02
```
