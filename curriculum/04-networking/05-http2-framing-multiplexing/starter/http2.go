package http2

import (
	"errors"
	"io"
)

const (
	FrameData         byte = 0x0
	FrameHeaders      byte = 0x1
	FrameSettings     byte = 0x4
	FrameGoAway       byte = 0x7
	FrameWindowUpdate byte = 0x8

	FlagEndStream  byte = 0x1
	FlagEndHeaders byte = 0x4
	FlagAck        byte = 0x1
)

// ErrWindowExhausted is returned when sending DATA exceeds connection or stream flow-control window.
var ErrWindowExhausted = errors.New("flow control window exhausted")

var errNotImplemented = errors.New("TODO: not implemented")

// FrameHeader represents the 9-byte RFC 7540 HTTP/2 frame header.
type FrameHeader struct {
	Length   uint32
	Type     byte
	Flags    byte
	StreamID uint32
}

// Frame is a parsed HTTP/2 frame.
type Frame struct {
	Header  FrameHeader
	Payload []byte
}

// WriteFrame serializes a Frame in RFC 7540 9-byte header format.
func WriteFrame(w io.Writer, f Frame) error {
	return errNotImplemented
}

// ReadFrame reads and parses a single Frame from r.
func ReadFrame(r io.Reader) (Frame, error) {
	return Frame{}, errNotImplemented
}

// HPACKTable implements dynamic-table header compression.
type HPACKTable struct{}

// NewHPACKTable initializes a dynamic table bounded to maxEntries entries.
func NewHPACKTable(maxEntries int) *HPACKTable {
	return &HPACKTable{}
}

// Encode compresses header pairs using the dynamic table with big-endian 2-byte lengths/indices
// ([0x00 | nameLen(uint16) | name | valLen(uint16) | val] or [0x01 | index(uint16)]).
func (t *HPACKTable) Encode(headers [][2]string) []byte {
	return nil
}

// Decode decompresses big-endian HPACK-Lite header bytes and atomically updates the dynamic table.
func (t *HPACKTable) Decode(raw []byte) ([][2]string, error) {
	return nil, errNotImplemented
}

// Conn manages multiplexed HTTP/2 streams and flow-control windows over rwc.
type Conn struct{}

// NewConn wraps rwc with initialWindow bytes of per-stream and connection flow control
// and a 64-entry HPACK dynamic table for outbound HEADERS compression.
func NewConn(rwc io.ReadWriteCloser, initialWindow int32) *Conn {
	return &Conn{}
}

// SendHeaders encodes and writes a HEADERS frame for streamID.
func (c *Conn) SendHeaders(streamID uint32, headers [][2]string, endStream bool) error {
	return errNotImplemented
}

// SendData writes a DATA frame for streamID if both stream and connection windows allow.
func (c *Conn) SendData(streamID uint32, data []byte, endStream bool) error {
	return errNotImplemented
}

// SendWindowUpdate sends a WINDOW_UPDATE frame for streamID (0 for connection-level).
func (c *Conn) SendWindowUpdate(streamID uint32, increment uint32) error {
	return errNotImplemented
}

// SendGoAway sends a GOAWAY frame signaling graceful shutdown.
func (c *Conn) SendGoAway(lastStreamID uint32, errCode uint32) error {
	return errNotImplemented
}

// NextFrame reads the next frame and applies incoming WINDOW_UPDATE increments to send windows.
func (c *Conn) NextFrame() (Frame, error) {
	return Frame{}, errNotImplemented
}

// StreamWindow returns the current outbound flow-control window for streamID.
func (c *Conn) StreamWindow(streamID uint32) int32 {
	return 0
}

// ConnWindow returns the current connection-level outbound flow-control window.
func (c *Conn) ConnWindow() int32 {
	return 0
}
