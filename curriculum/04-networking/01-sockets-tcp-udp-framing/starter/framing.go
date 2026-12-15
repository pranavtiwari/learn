package framing

import (
	"bufio"
	"errors"
	"io"
	"net"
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

// WriteFrame writes payload as a 4-byte big-endian length prefix followed
// by the payload. If len(payload) > MaxFrameSize it returns
// ErrFrameTooLarge WITHOUT writing anything.
func WriteFrame(w io.Writer, payload []byte) error {
	return ErrNotImplemented
}

// ReadFrame reads one length-prefixed frame from r.
// Clean EOF before the first header byte returns io.EOF; a partial
// header or partial payload returns io.ErrUnexpectedEOF; a header
// claiming more than MaxFrameSize returns ErrFrameTooLarge.
func ReadFrame(r io.Reader) ([]byte, error) {
	return nil, ErrNotImplemented
}

// WriteLine writes msg followed by '\n'. It rejects messages containing
// '\n' or '\r' (ErrInvalidMessage) and messages longer than MaxFrameSize.
func WriteLine(w io.Writer, msg string) error {
	return ErrNotImplemented
}

// ReadLine reads one '\n'-terminated line from r, stripping the trailing
// '\n' and an optional preceding '\r'. If maxLen <= 0, MaxFrameSize is
// used; a line longer than maxLen (excluding the newline) returns
// ErrLineTooLong. EOF at the start of a line returns "", io.EOF; EOF
// mid-line returns the partial line and io.ErrUnexpectedEOF.
func ReadLine(r *bufio.Reader, maxLen int) (string, error) {
	return "", ErrNotImplemented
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
	return ErrNotImplemented
}

// Receive reads one frame from the underlying connection.
func (f *FrameConn) Receive() ([]byte, error) {
	return nil, ErrNotImplemented
}

// SetDeadline sets read and write deadlines on the underlying connection.
func (f *FrameConn) SetDeadline(t time.Time) error {
	return ErrNotImplemented
}

// SetReadDeadline sets the read deadline on the underlying connection.
func (f *FrameConn) SetReadDeadline(t time.Time) error {
	return ErrNotImplemented
}

// SetWriteDeadline sets the write deadline on the underlying connection.
func (f *FrameConn) SetWriteDeadline(t time.Time) error {
	return ErrNotImplemented
}

// Close closes the underlying connection.
func (f *FrameConn) Close() error {
	return ErrNotImplemented
}

// LocalAddr returns the underlying connection's local address.
func (f *FrameConn) LocalAddr() net.Addr {
	return nil
}

// RemoteAddr returns the underlying connection's remote address.
func (f *FrameConn) RemoteAddr() net.Addr {
	return nil
}

// ServeEcho accepts connections on ln and echoes every frame back to the
// sender, one goroutine per connection. Closing ln makes ServeEcho
// return nil.
func ServeEcho(ln net.Listener) error {
	return ErrNotImplemented
}
