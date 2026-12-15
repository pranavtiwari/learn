package minihttp

import (
	"bufio"
	"bytes"
	"errors"
	"fmt"
	"io"
	"net"
	"strconv"
	"strings"
	"sync"
)

// Request represents a parsed HTTP/1.1 request.
type Request struct {
	Method  string
	Path    string
	Query   string
	Proto   string
	Headers map[string]string
	Body    []byte
}

// Response represents an HTTP/1.1 response to serialize.
type Response struct {
	StatusCode int
	Headers    map[string]string
	Body       []byte
}

// HandlerFunc handles a single HTTP request.
type HandlerFunc func(*Request) *Response

var statusReasons = map[int]string{
	200: "OK",
	201: "Created",
	204: "No Content",
	400: "Bad Request",
	404: "Not Found",
	405: "Method Not Allowed",
	500: "Internal Server Error",
}

// ParseRequest parses one HTTP/1.1 request from r.
func ParseRequest(r *bufio.Reader) (*Request, error) {
	reqLine, err := r.ReadString('\n')
	if err != nil {
		if errors.Is(err, io.EOF) && reqLine == "" {
			return nil, io.EOF
		}
		return nil, fmt.Errorf("read request line: %w", err)
	}
	reqLine = strings.TrimRight(reqLine, "\r\n")
	if reqLine == "" {
		return nil, errors.New("empty request line")
	}

	parts := strings.Split(reqLine, " ")
	if len(parts) != 3 || parts[0] == "" || parts[1] == "" || !strings.HasPrefix(parts[2], "HTTP/") {
		return nil, fmt.Errorf("malformed request line: %q", reqLine)
	}

	target := parts[1]
	path, query, _ := strings.Cut(target, "?")

	headers := make(map[string]string)
	for {
		line, err := r.ReadString('\n')
		if err != nil {
			return nil, fmt.Errorf("read header: %w", err)
		}
		line = strings.TrimRight(line, "\r\n")
		if line == "" {
			break
		}
		k, v, ok := strings.Cut(line, ":")
		if !ok || strings.TrimSpace(k) == "" {
			return nil, fmt.Errorf("malformed header: %q", line)
		}
		headers[strings.ToLower(strings.TrimSpace(k))] = strings.TrimSpace(v)
	}

	var body []byte
	if clStr, ok := headers["content-length"]; ok {
		cl, err := strconv.Atoi(clStr)
		if err != nil || cl < 0 {
			return nil, fmt.Errorf("invalid content-length: %q", clStr)
		}
		if cl > 0 {
			body = make([]byte, cl)
			if _, err := io.ReadFull(r, body); err != nil {
				return nil, fmt.Errorf("read body: %w", err)
			}
		}
	}

	return &Request{
		Method:  strings.ToUpper(parts[0]),
		Path:    path,
		Query:   query,
		Proto:   parts[2],
		Headers: headers,
		Body:    body,
	}, nil
}

// FormatResponse serializes an HTTP/1.1 response with Content-Length and Connection headers.
func FormatResponse(resp *Response, keepAlive bool) []byte {
	code := resp.StatusCode
	if code == 0 {
		code = 200
	}
	reason, ok := statusReasons[code]
	if !ok {
		reason = "OK"
	}

	var buf bytes.Buffer
	fmt.Fprintf(&buf, "HTTP/1.1 %d %s\r\n", code, reason)
	fmt.Fprintf(&buf, "Content-Length: %d\r\n", len(resp.Body))
	if keepAlive {
		buf.WriteString("Connection: keep-alive\r\n")
	} else {
		buf.WriteString("Connection: close\r\n")
	}
	for k, v := range resp.Headers {
		lower := strings.ToLower(k)
		if lower == "content-length" || lower == "connection" {
			continue
		}
		fmt.Fprintf(&buf, "%s: %s\r\n", k, v)
	}
	buf.WriteString("\r\n")
	buf.Write(resp.Body)
	return buf.Bytes()
}

// Server is a concurrent HTTP/1.1 server built directly on net.Listener.
type Server struct {
	mu     sync.RWMutex
	routes map[string]map[string]HandlerFunc // path -> method -> handler
	ln     net.Listener
	closed bool
}

// NewServer constructs an HTTP/1.1 Server.
func NewServer() *Server {
	return &Server{
		routes: make(map[string]map[string]HandlerFunc),
	}
}

// Handle registers a handler for an HTTP method and path.
func (s *Server) Handle(method, path string, h HandlerFunc) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.routes[path] == nil {
		s.routes[path] = make(map[string]HandlerFunc)
	}
	s.routes[path][strings.ToUpper(method)] = h
}

func (s *Server) dispatch(req *Request) *Response {
	s.mu.RLock()
	methods, pathExists := s.routes[req.Path]
	var h HandlerFunc
	if pathExists {
		h = methods[req.Method]
	}
	s.mu.RUnlock()

	if !pathExists {
		return &Response{StatusCode: 404, Body: []byte("not found\n")}
	}
	if h == nil {
		return &Response{StatusCode: 405, Body: []byte("method not allowed\n")}
	}
	return h(req)
}

func shouldKeepAlive(req *Request) bool {
	connHdr := strings.ToLower(req.Headers["connection"])
	if req.Proto == "HTTP/1.0" {
		return connHdr == "keep-alive"
	}
	return connHdr != "close"
}

func (s *Server) handleConn(conn net.Conn) {
	defer conn.Close()
	reader := bufio.NewReader(conn)

	for {
		req, err := ParseRequest(reader)
		if err != nil {
			if !errors.Is(err, io.EOF) {
				bad := FormatResponse(&Response{StatusCode: 400, Body: []byte("bad request\n")}, false)
				_, _ = conn.Write(bad)
			}
			return
		}

		keepAlive := shouldKeepAlive(req)
		resp := s.dispatch(req)
		if _, err := conn.Write(FormatResponse(resp, keepAlive)); err != nil {
			return
		}
		if !keepAlive {
			return
		}
	}
}

// Serve accepts connections on ln until Close() is called.
func (s *Server) Serve(ln net.Listener) error {
	s.mu.Lock()
	s.ln = ln
	s.mu.Unlock()

	for {
		conn, err := ln.Accept()
		if err != nil {
			s.mu.RLock()
			closed := s.closed
			s.mu.RUnlock()
			if closed || errors.Is(err, net.ErrClosed) {
				return nil
			}
			return err
		}
		go s.handleConn(conn)
	}
}

// Close closes the underlying listener.
func (s *Server) Close() error {
	s.mu.Lock()
	s.closed = true
	ln := s.ln
	s.mu.Unlock()
	if ln != nil {
		return ln.Close()
	}
	return nil
}
