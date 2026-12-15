package framing

import (
	"bufio"
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"net"
	"strings"
	"sync"
	"testing"
	"time"
)

func pipePair(t *testing.T) (net.Conn, net.Conn) {
	t.Helper()
	c1, c2 := net.Pipe()
	deadline := time.Now().Add(5 * time.Second)
	_ = c1.SetDeadline(deadline)
	_ = c2.SetDeadline(deadline)
	t.Cleanup(func() { _ = c1.Close(); _ = c2.Close() })
	return c1, c2
}

func TestFrameRoundTripPipe(t *testing.T) {
	c1, c2 := pipePair(t)
	payload := []byte("hello framing")
	go func() { _ = WriteFrame(c1, payload) }()
	got, err := ReadFrame(c2)
	if err != nil {
		t.Fatalf("ReadFrame: %v", err)
	}
	if !bytes.Equal(got, payload) {
		t.Fatalf("got %q, want %q", got, payload)
	}
}

func TestFragmentedWritesOneByteAtATime(t *testing.T) {
	c1, c2 := pipePair(t)
	payload := []byte("arrives in dribs and drabs")
	var wire bytes.Buffer
	if err := WriteFrame(&wire, payload); err != nil {
		t.Fatal(err)
	}
	go func() {
		for _, b := range wire.Bytes() {
			if _, err := c1.Write([]byte{b}); err != nil {
				return
			}
		}
	}()
	got, err := ReadFrame(c2)
	if err != nil {
		t.Fatalf("ReadFrame over fragmented sender: %v", err)
	}
	if !bytes.Equal(got, payload) {
		t.Fatalf("got %q, want %q", got, payload)
	}
}

func TestMultipleFramesInOrder(t *testing.T) {
	c1, c2 := pipePair(t)
	msgs := [][]byte{[]byte("first"), []byte("second frame"), []byte{0x00, 0xff, 0x10}}
	go func() {
		for _, m := range msgs {
			if err := WriteFrame(c1, m); err != nil {
				return
			}
		}
	}()
	for i, want := range msgs {
		got, err := ReadFrame(c2)
		if err != nil {
			t.Fatalf("frame %d: %v", i, err)
		}
		if !bytes.Equal(got, want) {
			t.Fatalf("frame %d: got %q, want %q", i, got, want)
		}
	}
}

func TestEmptyPayload(t *testing.T) {
	c1, c2 := pipePair(t)
	go func() { _ = WriteFrame(c1, nil) }()
	got, err := ReadFrame(c2)
	if err != nil {
		t.Fatalf("ReadFrame empty: %v", err)
	}
	if len(got) != 0 {
		t.Fatalf("expected empty payload, got %q", got)
	}
	// Also via a plain buffer (no connection involved).
	var buf bytes.Buffer
	if err := WriteFrame(&buf, []byte{}); err != nil {
		t.Fatal(err)
	}
	got2, err := ReadFrame(&buf)
	if err != nil || len(got2) != 0 {
		t.Fatalf("buffer empty roundtrip: %q, %v", got2, err)
	}
}

func TestLargePayload64KiB(t *testing.T) {
	payload := make([]byte, 64<<10)
	for i := range payload {
		payload[i] = byte(i % 251)
	}
	var buf bytes.Buffer
	if err := WriteFrame(&buf, payload); err != nil {
		t.Fatal(err)
	}
	got, err := ReadFrame(&buf)
	if err != nil {
		t.Fatalf("ReadFrame large: %v", err)
	}
	if !bytes.Equal(got, payload) {
		t.Fatal("64KiB payload mismatch")
	}
}

func TestWriteFrameOversizeWritesNothing(t *testing.T) {
	var buf bytes.Buffer
	err := WriteFrame(&buf, make([]byte, MaxFrameSize+1))
	if !errors.Is(err, ErrFrameTooLarge) {
		t.Fatalf("expected ErrFrameTooLarge, got %v", err)
	}
	if buf.Len() != 0 {
		t.Fatalf("oversize WriteFrame wrote %d bytes; must write nothing", buf.Len())
	}
}

func TestReadFrameOversizeHeader(t *testing.T) {
	var hdr [4]byte
	binary.BigEndian.PutUint32(hdr[:], uint32(MaxFrameSize+1))
	// No body at all: must fail on the header, not allocate/wait for a body.
	_, err := ReadFrame(bytes.NewReader(hdr[:]))
	if !errors.Is(err, ErrFrameTooLarge) {
		t.Fatalf("expected ErrFrameTooLarge, got %v", err)
	}
}

func TestReadFrameCleanEOF(t *testing.T) {
	_, err := ReadFrame(bytes.NewReader(nil))
	if !errors.Is(err, io.EOF) {
		t.Fatalf("expected io.EOF, got %v", err)
	}
	if errors.Is(err, io.ErrUnexpectedEOF) {
		t.Fatal("clean EOF must not be reported as ErrUnexpectedEOF")
	}
}

func TestReadFrameTruncatedHeader(t *testing.T) {
	_, err := ReadFrame(bytes.NewReader([]byte{0x00, 0x00}))
	if !errors.Is(err, io.ErrUnexpectedEOF) {
		t.Fatalf("expected ErrUnexpectedEOF, got %v", err)
	}
}

func TestReadFrameTruncatedPayload(t *testing.T) {
	var hdr [4]byte
	binary.BigEndian.PutUint32(hdr[:], 5)
	wire := append(hdr[:], []byte("ab")...)
	_, err := ReadFrame(bytes.NewReader(wire))
	if !errors.Is(err, io.ErrUnexpectedEOF) {
		t.Fatalf("partial payload: expected ErrUnexpectedEOF, got %v", err)
	}
	// Header promises bytes, stream ends immediately.
	_, err = ReadFrame(bytes.NewReader(hdr[:]))
	if !errors.Is(err, io.ErrUnexpectedEOF) {
		t.Fatalf("missing payload: expected ErrUnexpectedEOF, got %v", err)
	}
}

func TestWriteLineRejectsEmbeddedNewlines(t *testing.T) {
	for _, bad := range []string{"a\nb", "a\rb", "trailing\n"} {
		var buf bytes.Buffer
		if err := WriteLine(&buf, bad); !errors.Is(err, ErrInvalidMessage) {
			t.Fatalf("WriteLine(%q): expected ErrInvalidMessage, got %v", bad, err)
		}
		if buf.Len() != 0 {
			t.Fatalf("WriteLine(%q) wrote %d bytes on error", bad, buf.Len())
		}
	}
	var buf bytes.Buffer
	if err := WriteLine(&buf, strings.Repeat("x", MaxFrameSize+1)); !errors.Is(err, ErrLineTooLong) {
		t.Fatalf("oversize WriteLine: expected ErrLineTooLong, got %v", err)
	}
}

func TestLineRoundTrip(t *testing.T) {
	var buf bytes.Buffer
	if err := WriteLine(&buf, "hello line"); err != nil {
		t.Fatal(err)
	}
	if err := WriteLine(&buf, "second"); err != nil {
		t.Fatal(err)
	}
	r := bufio.NewReader(&buf)
	l1, err := ReadLine(r, 1024)
	if err != nil || l1 != "hello line" {
		t.Fatalf("line1: %q, %v", l1, err)
	}
	l2, err := ReadLine(r, 1024)
	if err != nil || l2 != "second" {
		t.Fatalf("line2: %q, %v", l2, err)
	}
}

func TestReadLineCRLFStripped(t *testing.T) {
	r := bufio.NewReader(strings.NewReader("hello\r\nworld\n"))
	l1, err := ReadLine(r, 1024)
	if err != nil || l1 != "hello" {
		t.Fatalf("CRLF line: %q, %v", l1, err)
	}
	l2, err := ReadLine(r, 1024)
	if err != nil || l2 != "world" {
		t.Fatalf("LF line: %q, %v", l2, err)
	}
}

func TestReadLineSplitAcrossWrites(t *testing.T) {
	c1, c2 := pipePair(t)
	go func() {
		for _, chunk := range []string{"hel", "lo wo", "rld\nnext"} {
			if _, err := c1.Write([]byte(chunk)); err != nil {
				return
			}
			time.Sleep(time.Millisecond)
		}
		_, _ = c1.Write([]byte(" line\n"))
	}()
	r := bufio.NewReader(c2)
	l1, err := ReadLine(r, 1024)
	if err != nil || l1 != "hello world" {
		t.Fatalf("split line1: %q, %v", l1, err)
	}
	l2, err := ReadLine(r, 1024)
	if err != nil || l2 != "next line" {
		t.Fatalf("split line2: %q, %v", l2, err)
	}
}

func TestReadLineTooLong(t *testing.T) {
	r := bufio.NewReader(strings.NewReader("123456\n"))
	if _, err := ReadLine(r, 5); !errors.Is(err, ErrLineTooLong) {
		t.Fatalf("expected ErrLineTooLong, got %v", err)
	}
	// Exactly maxLen is fine, including with CRLF.
	r2 := bufio.NewReader(strings.NewReader("12345\r\n"))
	line, err := ReadLine(r2, 5)
	if err != nil || line != "12345" {
		t.Fatalf("exactly-maxLen CRLF line: %q, %v", line, err)
	}
	// maxLen <= 0 falls back to MaxFrameSize.
	r3 := bufio.NewReader(strings.NewReader("short\n"))
	line, err = ReadLine(r3, 0)
	if err != nil || line != "short" {
		t.Fatalf("default maxLen line: %q, %v", line, err)
	}
}

func TestReadLineEOFMidLine(t *testing.T) {
	r := bufio.NewReader(strings.NewReader("partial"))
	line, err := ReadLine(r, 1024)
	if line != "partial" || !errors.Is(err, io.ErrUnexpectedEOF) {
		t.Fatalf("EOF mid-line: %q, %v", line, err)
	}
	r2 := bufio.NewReader(strings.NewReader(""))
	line, err = ReadLine(r2, 1024)
	if line != "" || !errors.Is(err, io.EOF) {
		t.Fatalf("EOF at line start: %q, %v", line, err)
	}
}

func TestFrameConnSendReceiveAndDeadline(t *testing.T) {
	c1, c2 := pipePair(t)
	client, server := NewFrameConn(c1), NewFrameConn(c2)
	if client.LocalAddr() == nil || client.RemoteAddr() == nil {
		t.Fatal("LocalAddr/RemoteAddr must pass through to the conn")
	}
	go func() {
		payload, err := server.Receive()
		if err != nil {
			return
		}
		_ = server.Send(append(payload, '!'))
	}()
	if err := client.Send([]byte("ping")); err != nil {
		t.Fatal(err)
	}
	got, err := client.Receive()
	if err != nil || string(got) != "ping!" {
		t.Fatalf("FrameConn echo: %q, %v", got, err)
	}

	// Read deadline: nobody sends, Receive must time out promptly.
	fc := NewFrameConn(c2)
	if err := fc.SetDeadline(time.Now().Add(50 * time.Millisecond)); err != nil {
		t.Fatal(err)
	}
	start := time.Now()
	_, err = fc.Receive()
	if err == nil {
		t.Fatal("expected timeout error from Receive with deadline set")
	}
	if elapsed := time.Since(start); elapsed > 2*time.Second {
		t.Fatalf("deadline not honored: Receive took %v", elapsed)
	}
	var netErr net.Error
	if errors.As(err, &netErr) && !netErr.Timeout() {
		t.Fatalf("expected a timeout error, got %v", err)
	}
	// SetReadDeadline/SetWriteDeadline pass through without error.
	_ = fc.SetReadDeadline(time.Now().Add(time.Second))
	_ = fc.SetWriteDeadline(time.Now().Add(time.Second))
}

func TestServeEchoConcurrentTCP(t *testing.T) {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	serveErr := make(chan error, 1)
	go func() { serveErr <- ServeEcho(ln) }()

	const clients, framesPerClient = 8, 20
	var wg sync.WaitGroup
	errs := make(chan error, clients)
	for id := 0; id < clients; id++ {
		wg.Add(1)
		go func(id int) {
			defer wg.Done()
			conn, err := net.DialTimeout("tcp", ln.Addr().String(), 2*time.Second)
			if err != nil {
				errs <- err
				return
			}
			defer conn.Close()
			fc := NewFrameConn(conn)
			_ = fc.SetDeadline(time.Now().Add(5 * time.Second))
			for seq := 0; seq < framesPerClient; seq++ {
				payload := []byte(fmt.Sprintf("client-%d-frame-%02d", id, seq))
				if err := fc.Send(payload); err != nil {
					errs <- fmt.Errorf("client %d send %d: %w", id, seq, err)
					return
				}
				got, err := fc.Receive()
				if err != nil {
					errs <- fmt.Errorf("client %d receive %d: %w", id, seq, err)
					return
				}
				if !bytes.Equal(got, payload) {
					errs <- fmt.Errorf("client %d frame %d: got %q, want %q", id, seq, got, payload)
					return
				}
			}
		}(id)
	}
	wg.Wait()
	close(errs)
	for err := range errs {
		t.Fatal(err)
	}

	// Closing the listener must make ServeEcho return nil, promptly.
	_ = ln.Close()
	select {
	case err := <-serveErr:
		if err != nil {
			t.Fatalf("ServeEcho returned %v after listener close, want nil", err)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("ServeEcho did not return after listener close")
	}
}

func BenchmarkWriteFrame(b *testing.B) {
	payload := bytes.Repeat([]byte("x"), 4096)
	var buf bytes.Buffer
	buf.Grow(8192)
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		buf.Reset()
		if err := WriteFrame(&buf, payload); err != nil {
			b.Fatal(err)
		}
	}
}

func BenchmarkReadFrame(b *testing.B) {
	payload := bytes.Repeat([]byte("y"), 4096)
	var buf bytes.Buffer
	if err := WriteFrame(&buf, payload); err != nil {
		b.Fatal(err)
	}
	data := buf.Bytes()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		got, err := ReadFrame(bytes.NewReader(data))
		if err != nil {
			b.Fatal(err)
		}
		_ = got
	}
}

func BenchmarkReadLine(b *testing.B) {
	data := []byte(strings.Repeat("z", 1024) + "\n")
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		line, err := ReadLine(bufio.NewReader(bytes.NewReader(data)), MaxFrameSize)
		if err != nil {
			b.Fatal(err)
		}
		_ = line
	}
}
