package minihttp

import (
	"bufio"
	"errors"
	"net"
)

// ErrNotImplemented is returned by unimplemented starter methods.
var ErrNotImplemented = errors.New("TODO: not implemented")

// Request represents a parsed HTTP/1.1 request.
type Request struct {
	Method  string
	Path    string
	Query   string
	Proto   string
	Headers map[string]string // lowercased header names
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

// Server is a concurrent HTTP/1.1 server built directly on net.Listener.
type Server struct{}

// NewServer constructs an HTTP/1.1 Server.
func NewServer() *Server {
	return &Server{}
}

// ParseRequest parses one HTTP/1.1 request from r.
// Returns io.EOF when the connection is cleanly closed before any bytes are read.
func ParseRequest(r *bufio.Reader) (*Request, error) {
	return nil, ErrNotImplemented
}

// FormatResponse serializes an HTTP/1.1 response with Content-Length and Connection headers.
func FormatResponse(resp *Response, keepAlive bool) []byte {
	return nil
}

// Handle registers a handler for an HTTP method and path.
func (s *Server) Handle(method, path string, h HandlerFunc) {
	// TODO: implement
}

// Serve accepts connections on ln until Close() is called or ln fails.
func (s *Server) Serve(ln net.Listener) error {
	return ErrNotImplemented
}

// Close closes the underlying listener.
func (s *Server) Close() error {
	return ErrNotImplemented
}
