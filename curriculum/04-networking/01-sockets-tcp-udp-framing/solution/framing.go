package framing

import (
	"bufio"
	"bytes"
	"encoding/binary"
	"errors"
	"io"
	"net"
	"strings"
	"time"
)

// ErrNotImplemented is returned by unimplemented starter methods.
var ErrNotImplemented = errors.New("TODO: not implemented")

// MaxFrameSize caps a single frame/line payload at 1 MiB. Enforce it
// BEFORE allocating a payload buffer, so a hostile header cannot force
// a huge allocation.
const MaxFrameSize = 1 << 20

var (
	ErrFrameTooLarge  = errors.New("frame too large")
	ErrLineTooLong    = errors.New("line too long")
	ErrInvalidMessage = errors.New("invalid message")
)

// writeAll loops until every byte is written or an error occurs; a short
// write with no error is io.ErrShortWrite territory.
func writeAll(w io.Writer, b []byte) error {
	for len(b) > 0 {
		n, err := w.Write(b)
		if err != nil {
			return err
		}
		if n <= 0 {
			return io.ErrShortWrite
		}
		b = b[n:]
	}
	return nil
}

// WriteFrame writes payload as a 4-byte big-endian length prefix followed
// by the payload. If len(payload) > MaxFrameSize it returns
// ErrFrameTooLarge WITHOUT writing anything, so the stream is never left
// holding half a frame.
func WriteFrame(w io.Writer, payload []byte) error {
	if len(payload) > MaxFrameSize {
		return ErrFrameTooLarge
	}
	var buf bytes.Buffer
	buf.Grow(4 + len(payload))
	var hdr [4]byte
	binary.BigEndian.PutUint32(hdr[:], uint32(len(payload)))
	buf.Write(hdr[:])
	buf.Write(payload)
	return writeAll(w, buf.Bytes())
}

// ReadFrame reads one length-prefixed frame from r.
// Clean EOF before the first header byte returns io.EOF; a partial
// header or partial payload returns io.ErrUnexpectedEOF; a header
// claiming more than MaxFrameSize returns ErrFrameTooLarge before any
// payload allocation.
func ReadFrame(r io.Reader) ([]byte, error) {
	var hdr [4]byte
	if _, err := io.ReadFull(r, hdr[:]); err != nil {
		// ReadFull already distinguishes: EOF = no bytes read,
		// ErrUnexpectedEOF = some but not all header bytes read.
		return nil, err
	}
	n := binary.BigEndian.Uint32(hdr[:])
	if n > MaxFrameSize {
		return nil, ErrFrameTooLarge
	}
	if n == 0 {
		return []byte{}, nil
	}
	payload := make([]byte, n)
	if _, err := io.ReadFull(r, payload); err != nil {
		if errors.Is(err, io.EOF) {
			// Header promised n bytes but the stream ended before
			// a single payload byte: still a truncated frame.
			return nil, io.ErrUnexpectedEOF
		}
		return nil, err
	}
	return payload, nil
}

// WriteLine writes msg followed by '\n'. Messages containing '\n' or
// '\r' are rejected with ErrInvalidMessage (they would corrupt framing);
// messages longer than MaxFrameSize are rejected with ErrLineTooLong.
func WriteLine(w io.Writer, msg string) error {
	if strings.ContainsAny(msg, "\n\r") {
		return ErrInvalidMessage
	}
	if len(msg) > MaxFrameSize {
		return ErrLineTooLong
	}
	return writeAll(w, []byte(msg+"\n"))
}

// ReadLine reads one '\n'-terminated line from r, stripping the trailing
// '\n' and an optional preceding '\r'. If maxLen <= 0, MaxFrameSize is
// used; a line longer than maxLen (excluding the newline) returns
// ErrLineTooLong. EOF at the start of a line returns "", io.EOF; EOF
// mid-line returns the partial line and io.ErrUnexpectedEOF.
func ReadLine(r *bufio.Reader, maxLen int) (string, error) {
	if maxLen <= 0 {
		maxLen = MaxFrameSize
	}
	var buf []byte
	for {
		frag, err := r.ReadSlice('\n')
		if len(frag) > 0 {
			// Account for the terminator so a line of exactly
			// maxLen + CRLF is not wrongly rejected.
			contentLen := len(buf) + len(frag)
			if frag[len(frag)-1] == '\n' {
				contentLen--
				if len(frag) >= 2 && frag[len(frag)-2] == '\r' {
					contentLen--
				} else if len(frag) == 1 && len(buf) > 0 && buf[len(buf)-1] == '\r' {
					contentLen--
				}
			}
			if contentLen > maxLen {
				return "", ErrLineTooLong
			}
			buf = append(buf, frag...)
		}
		if errors.Is(err, bufio.ErrBufferFull) {
			continue
		}
		if err != nil {
			if errors.Is(err, io.EOF) {
				if len(buf) == 0 {
					return "", io.EOF
				}
				return string(buf), io.ErrUnexpectedEOF
			}
			if len(buf) > 0 {
				return string(buf), err
			}
			return "", err
		}
		// err == nil: frag ended with '\n', line is complete.
		line := strings.TrimSuffix(string(buf), "\n")
		line = strings.TrimSuffix(line, "\r")
		return line, nil
	}
}

// FrameConn wraps a net.Conn with framed Send/Receive.
type FrameConn struct {
	conn net.Conn
}

// NewFrameConn wraps c in a FrameConn.
func NewFrameConn(c net.Conn) *FrameConn {
	return &FrameConn{conn: c}
}

// Send writes one frame to the underlying connection.
func (f *FrameConn) Send(payload []byte) error {
	return WriteFrame(f.conn, payload)
}

// Receive reads one frame from the underlying connection.
func (f *FrameConn) Receive() ([]byte, error) {
	return ReadFrame(f.conn)
}

// SetDeadline sets read and write deadlines on the underlying connection.
func (f *FrameConn) SetDeadline(t time.Time) error {
	return f.conn.SetDeadline(t)
}

// SetReadDeadline sets the read deadline on the underlying connection.
func (f *FrameConn) SetReadDeadline(t time.Time) error {
	return f.conn.SetReadDeadline(t)
}

// SetWriteDeadline sets the write deadline on the underlying connection.
func (f *FrameConn) SetWriteDeadline(t time.Time) error {
	return f.conn.SetWriteDeadline(t)
}

// Close closes the underlying connection.
func (f *FrameConn) Close() error {
	return f.conn.Close()
}

// LocalAddr returns the underlying connection's local address.
func (f *FrameConn) LocalAddr() net.Addr {
	return f.conn.LocalAddr()
}

// RemoteAddr returns the underlying connection's remote address.
func (f *FrameConn) RemoteAddr() net.Addr {
	return f.conn.RemoteAddr()
}

// ServeEcho accepts connections on ln and echoes every frame back to the
// sender, one goroutine per connection. Closing ln makes ServeEcho
// return nil; a client disconnecting cleanly just closes its connection.
func ServeEcho(ln net.Listener) error {
	for {
		conn, err := ln.Accept()
		if err != nil {
			if errors.Is(err, net.ErrClosed) {
				return nil
			}
			return err
		}
		go serveEchoConn(conn)
	}
}

func serveEchoConn(conn net.Conn) {
	defer conn.Close()
	fc := NewFrameConn(conn)
	for {
		payload, err := fc.Receive()
		if err != nil {
			return
		}
		if err := fc.Send(payload); err != nil {
			return
		}
	}
}
