package minihttp

import (
	"bufio"
	"bytes"
	"context"
	"fmt"
	"io"
	"net"
	"net/http"
	"strings"
	"sync"
	"testing"
	"time"
)

type pipeAddr struct{}

func (pipeAddr) Network() string { return "pipe" }
func (pipeAddr) String() string  { return "minihttp.local" }

// pipeListener is an in-memory net.Listener backed by net.Pipe(), allowing
// real wire-level HTTP/1.1 testing without binding OS TCP sockets.
type pipeListener struct {
	ch     chan net.Conn
	closed chan struct{}
	once   sync.Once
}

func newPipeListener() *pipeListener {
	return &pipeListener{
		ch:     make(chan net.Conn),
		closed: make(chan struct{}),
	}
}

func (p *pipeListener) Accept() (net.Conn, error) {
	select {
	case c := <-p.ch:
		return c, nil
	case <-p.closed:
		return nil, net.ErrClosed
	}
}

func (p *pipeListener) Close() error {
	p.once.Do(func() { close(p.closed) })
	return nil
}

func (p *pipeListener) Addr() net.Addr { return pipeAddr{} }

func (p *pipeListener) Dial() (net.Conn, error) {
	c1, c2 := net.Pipe()
	select {
	case p.ch <- c2:
		return c1, nil
	case <-p.closed:
		_ = c1.Close()
		_ = c2.Close()
		return nil, net.ErrClosed
	case <-time.After(500 * time.Millisecond):
		_ = c1.Close()
		_ = c2.Close()
		return nil, fmt.Errorf("server did not accept connection in time")
	}
}

func startTestServer(t *testing.T, s *Server) (*pipeListener, *http.Client) {
	t.Helper()
	pl := newPipeListener()
	go func() {
		defer pl.Close()
		_ = s.Serve(pl)
	}()
	client := &http.Client{
		Timeout: 2 * time.Second,
		Transport: &http.Transport{
			DialContext: func(_ context.Context, _, _ string) (net.Conn, error) {
				return pl.Dial()
			},
		},
	}
	t.Cleanup(func() {
		client.CloseIdleConnections()
		_ = s.Close()
		_ = pl.Close()
	})
	return pl, client
}

func TestParseRequest(t *testing.T) {
	raw := "POST /items?limit=10 HTTP/1.1\r\n" +
		"Host: example.com\r\n" +
		"X-Custom-Header: Hello\r\n" +
		"Content-Length: 11\r\n" +
		"\r\n" +
		"hello world"

	req, err := ParseRequest(bufio.NewReader(strings.NewReader(raw)))
	if err != nil {
		t.Fatalf("ParseRequest failed: %v", err)
	}
	if req.Method != "POST" || req.Path != "/items" || req.Query != "limit=10" || req.Proto != "HTTP/1.1" {
		t.Fatalf("unexpected request line fields: %+v", req)
	}
	if req.Headers["x-custom-header"] != "Hello" {
		t.Fatalf("expected lowercased header x-custom-header='Hello', got %v", req.Headers)
	}
	if string(req.Body) != "hello world" {
		t.Fatalf("unexpected body: %q", req.Body)
	}

	// Malformed request must fail
	if _, err := ParseRequest(bufio.NewReader(strings.NewReader("BADLINE\r\n\r\n"))); err == nil {
		t.Fatal("expected error on malformed request line")
	}
}

func TestLiveServerWithStdlibHTTPClient(t *testing.T) {
	s := NewServer()
	s.Handle("GET", "/hello", func(r *Request) *Response {
		return &Response{
			StatusCode: 200,
			Headers:    map[string]string{"Content-Type": "text/plain"},
			Body:       []byte("hello " + r.Query),
		}
	})
	s.Handle("POST", "/echo", func(r *Request) *Response {
		return &Response{
			StatusCode: 201,
			Body:       r.Body,
		}
	})

	_, client := startTestServer(t, s)

	// 1. GET with query string
	resp, err := client.Get("http://minihttp.local/hello?name=ada")
	if err != nil {
		t.Fatalf("GET /hello failed: %v", err)
	}
	body, _ := io.ReadAll(resp.Body)
	_ = resp.Body.Close()
	if resp.StatusCode != 200 || string(body) != "hello name=ada" {
		t.Fatalf("GET /hello got %d %q", resp.StatusCode, body)
	}

	// 2. POST with body
	resp2, err := client.Post("http://minihttp.local/echo", "application/json", strings.NewReader(`{"ok":true}`))
	if err != nil {
		t.Fatalf("POST /echo failed: %v", err)
	}
	body2, _ := io.ReadAll(resp2.Body)
	_ = resp2.Body.Close()
	if resp2.StatusCode != 201 || string(body2) != `{"ok":true}` {
		t.Fatalf("POST /echo got %d %q", resp2.StatusCode, body2)
	}

	// 3. 404 Not Found & 405 Method Not Allowed
	resp404, err := client.Get("http://minihttp.local/missing")
	if err != nil {
		t.Fatal(err)
	}
	_ = resp404.Body.Close()
	if resp404.StatusCode != 404 {
		t.Fatalf("expected 404, got %d", resp404.StatusCode)
	}

	resp405, err := client.Get("http://minihttp.local/echo")
	if err != nil {
		t.Fatal(err)
	}
	_ = resp405.Body.Close()
	if resp405.StatusCode != 405 {
		t.Fatalf("expected 405, got %d", resp405.StatusCode)
	}
}

func TestKeepAliveMultipleRequestsOnSingleTCPConn(t *testing.T) {
	s := NewServer()
	s.Handle("GET", "/ping", func(r *Request) *Response {
		return &Response{StatusCode: 200, Body: []byte("pong")}
	})
	pl, _ := startTestServer(t, s)

	conn, err := pl.Dial()
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	_ = conn.SetDeadline(time.Now().Add(2 * time.Second))

	// Send 2 requests sequentially on the same connection, 2nd closes.
	// Write asynchronously because net.Pipe is unbuffered while the server writes resp1 before reading req2.
	req1 := "GET /ping HTTP/1.1\r\nHost: localhost\r\n\r\n"
	req2 := "GET /ping HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"
	writeErr := make(chan error, 1)
	go func() {
		if _, err := conn.Write([]byte(req1)); err != nil {
			writeErr <- err
			return
		}
		_, err := conn.Write([]byte(req2))
		writeErr <- err
	}()

	rawResp, err := io.ReadAll(conn)
	if err != nil {
		t.Fatalf("ReadAll failed: %v", err)
	}
	if err := <-writeErr; err != nil {
		t.Fatalf("Write failed: %v", err)
	}
	if count := bytes.Count(rawResp, []byte("pong")); count != 2 {
		t.Fatalf("expected 2 'pong' responses on single keep-alive conn, got %d:\n%s", count, rawResp)
	}
}

func TestConcurrentRequests(t *testing.T) {
	s := NewServer()
	s.Handle("GET", "/item", func(r *Request) *Response {
		return &Response{StatusCode: 200, Body: []byte(r.Query)}
	})
	_, client := startTestServer(t, s)

	var wg sync.WaitGroup
	errs := make(chan error, 20)

	for i := 0; i < 20; i++ {
		wg.Add(1)
		go func(id int) {
			defer wg.Done()
			resp, err := client.Get(fmt.Sprintf("http://minihttp.local/item?id=%d", id))
			if err != nil {
				errs <- err
				return
			}
			b, _ := io.ReadAll(resp.Body)
			_ = resp.Body.Close()
			want := fmt.Sprintf("id=%d", id)
			if resp.StatusCode != 200 || string(b) != want {
				errs <- fmt.Errorf("got %d %q, want %q", resp.StatusCode, b, want)
			}
		}(i)
	}
	wg.Wait()
	close(errs)
	for err := range errs {
		t.Fatal(err)
	}
}
