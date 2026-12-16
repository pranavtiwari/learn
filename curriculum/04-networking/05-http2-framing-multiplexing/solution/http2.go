package http2

import (
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"math"
	"sync"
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

	maxFramePayload = 0xFFFFFF
	maxWindowSize   = 0x7FFFFFFF
	defaultHPACKCap = 64
)

// ErrWindowExhausted is returned when sending DATA exceeds connection or stream flow-control window.
var ErrWindowExhausted = errors.New("flow control window exhausted")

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
	if len(f.Payload) > maxFramePayload {
		return errors.New("http2: frame payload exceeds 24-bit length")
	}
	var hdr [9]byte
	n := uint32(len(f.Payload))
	hdr[0] = byte(n >> 16)
	hdr[1] = byte(n >> 8)
	hdr[2] = byte(n)
	hdr[3] = f.Header.Type
	hdr[4] = f.Header.Flags
	binary.BigEndian.PutUint32(hdr[5:9], f.Header.StreamID&0x7FFFFFFF)

	buf := make([]byte, 9+len(f.Payload))
	copy(buf[:9], hdr[:])
	copy(buf[9:], f.Payload)
	_, err := w.Write(buf)
	return err
}

// ReadFrame reads and parses a single Frame from r.
func ReadFrame(r io.Reader) (Frame, error) {
	var hdr [9]byte
	if _, err := io.ReadFull(r, hdr[:]); err != nil {
		return Frame{}, err
	}
	length := uint32(hdr[0])<<16 | uint32(hdr[1])<<8 | uint32(hdr[2])
	payload := make([]byte, length)
	if length > 0 {
		if _, err := io.ReadFull(r, payload); err != nil {
			return Frame{}, err
		}
	}
	return Frame{
		Header: FrameHeader{
			Length:   length,
			Type:     hdr[3],
			Flags:    hdr[4],
			StreamID: binary.BigEndian.Uint32(hdr[5:9]) & 0x7FFFFFFF,
		},
		Payload: payload,
	}, nil
}

// HPACKTable implements dynamic-table header compression.
type HPACKTable struct {
	maxEntries int
	entries    [][2]string
}

// NewHPACKTable initializes a dynamic table bounded to maxEntries entries.
func NewHPACKTable(maxEntries int) *HPACKTable {
	if maxEntries <= 0 {
		maxEntries = defaultHPACKCap
	}
	return &HPACKTable{maxEntries: maxEntries}
}

func (t *HPACKTable) insert(pair [2]string) {
	t.entries = append([][2]string{pair}, t.entries...)
	if len(t.entries) > t.maxEntries {
		t.entries = t.entries[:t.maxEntries]
	}
}

func (t *HPACKTable) find(pair [2]string) int {
	for i, e := range t.entries {
		if e == pair {
			return i
		}
	}
	return -1
}

// Encode compresses header pairs using the dynamic table with big-endian 2-byte lengths/indices.
func (t *HPACKTable) Encode(headers [][2]string) []byte {
	var buf bytes.Buffer
	for _, h := range headers {
		if idx := t.find(h); idx >= 0 && idx <= math.MaxUint16 {
			var b [3]byte
			b[0] = 0x01
			binary.BigEndian.PutUint16(b[1:3], uint16(idx))
			buf.Write(b[:])
		} else {
			if len(h[0]) > math.MaxUint16 || len(h[1]) > math.MaxUint16 {
				panic("hpack: header name or value exceeds uint16 maximum length")
			}
			buf.WriteByte(0x00)
			var lbuf [2]byte
			binary.BigEndian.PutUint16(lbuf[:], uint16(len(h[0])))
			buf.Write(lbuf[:])
			buf.WriteString(h[0])
			binary.BigEndian.PutUint16(lbuf[:], uint16(len(h[1])))
			buf.Write(lbuf[:])
			buf.WriteString(h[1])
			t.insert(h)
		}
	}
	return buf.Bytes()
}

// Decode decompresses big-endian HPACK-Lite header bytes and atomically updates the dynamic table.
func (t *HPACKTable) Decode(raw []byte) ([][2]string, error) {
	tmp := HPACKTable{
		maxEntries: t.maxEntries,
		entries:    append([][2]string(nil), t.entries...),
	}
	var out [][2]string
	i := 0
	for i < len(raw) {
		tag := raw[i]
		i++
		switch tag {
		case 0x01:
			if i+2 > len(raw) {
				return nil, errors.New("hpack: truncated indexed entry")
			}
			idx := int(binary.BigEndian.Uint16(raw[i : i+2]))
			i += 2
			if idx >= len(tmp.entries) {
				return nil, fmt.Errorf("hpack: invalid table index %d", idx)
			}
			out = append(out, tmp.entries[idx])
		case 0x00:
			if i+2 > len(raw) {
				return nil, errors.New("hpack: truncated name length")
			}
			nLen := int(binary.BigEndian.Uint16(raw[i : i+2]))
			i += 2
			if i+nLen+2 > len(raw) {
				return nil, errors.New("hpack: truncated header name")
			}
			name := string(raw[i : i+nLen])
			i += nLen
			vLen := int(binary.BigEndian.Uint16(raw[i : i+2]))
			i += 2
			if i+vLen > len(raw) {
				return nil, errors.New("hpack: truncated header value")
			}
			val := string(raw[i : i+vLen])
			i += vLen
			pair := [2]string{name, val}
			tmp.insert(pair)
			out = append(out, pair)
		default:
			return nil, fmt.Errorf("hpack: unknown entry tag 0x%02x", tag)
		}
	}
	t.entries = tmp.entries
	return out, nil
}

// Conn manages multiplexed HTTP/2 streams and flow-control windows over rwc.
type Conn struct {
	rwc           io.ReadWriteCloser
	writeMu       sync.Mutex
	stateMu       sync.Mutex
	initialWindow int32
	connWindow    int32
	streamWindows map[uint32]int32
	encTable      *HPACKTable
}

// NewConn wraps rwc with initialWindow bytes of per-stream and connection flow control
// and a 64-entry HPACK dynamic table for outbound HEADERS compression.
func NewConn(rwc io.ReadWriteCloser, initialWindow int32) *Conn {
	if initialWindow <= 0 {
		initialWindow = 65535
	}
	return &Conn{
		rwc:           rwc,
		initialWindow: initialWindow,
		connWindow:    initialWindow,
		streamWindows: make(map[uint32]int32),
		encTable:      NewHPACKTable(defaultHPACKCap),
	}
}

func (c *Conn) streamWinLocked(streamID uint32) int32 {
	w, ok := c.streamWindows[streamID]
	if !ok {
		w = c.initialWindow
		c.streamWindows[streamID] = w
	}
	return w
}

// SendHeaders encodes and writes a HEADERS frame for streamID.
func (c *Conn) SendHeaders(streamID uint32, headers [][2]string, endStream bool) error {
	streamID &= 0x7FFFFFFF
	if streamID == 0 {
		return errors.New("http2: HEADERS frame requires non-zero streamID")
	}

	c.writeMu.Lock()
	defer c.writeMu.Unlock()

	c.stateMu.Lock()
	snapshot := append([][2]string(nil), c.encTable.entries...)
	payload := c.encTable.Encode(headers)
	if len(payload) > maxFramePayload {
		c.encTable.entries = snapshot
		c.stateMu.Unlock()
		return errors.New("http2: HEADERS payload exceeds 24-bit frame length")
	}
	_ = c.streamWinLocked(streamID)
	c.stateMu.Unlock()

	flags := FlagEndHeaders
	if endStream {
		flags |= FlagEndStream
	}
	if err := WriteFrame(c.rwc, Frame{
		Header: FrameHeader{
			Type:     FrameHeaders,
			Flags:    flags,
			StreamID: streamID,
		},
		Payload: payload,
	}); err != nil {
		c.stateMu.Lock()
		c.encTable.entries = snapshot
		c.stateMu.Unlock()
		return err
	}
	return nil
}

// SendData writes a DATA frame for streamID if both stream and connection windows allow.
func (c *Conn) SendData(streamID uint32, data []byte, endStream bool) error {
	streamID &= 0x7FFFFFFF
	if streamID == 0 {
		return errors.New("http2: DATA frame requires non-zero streamID")
	}
	if len(data) > maxFramePayload {
		return errors.New("http2: DATA payload exceeds 24-bit frame length")
	}
	size := int32(len(data))

	c.stateMu.Lock()
	sw := c.streamWinLocked(streamID)
	if size > c.connWindow || size > sw {
		c.stateMu.Unlock()
		return ErrWindowExhausted
	}
	c.connWindow -= size
	c.streamWindows[streamID] = sw - size
	c.stateMu.Unlock()

	var flags byte
	if endStream {
		flags |= FlagEndStream
	}

	c.writeMu.Lock()
	err := WriteFrame(c.rwc, Frame{
		Header: FrameHeader{
			Type:     FrameData,
			Flags:    flags,
			StreamID: streamID,
		},
		Payload: data,
	})
	c.writeMu.Unlock()

	if err != nil {
		c.stateMu.Lock()
		c.connWindow += size
		c.streamWindows[streamID] += size
		c.stateMu.Unlock()
		return err
	}
	return nil
}

// SendWindowUpdate sends a WINDOW_UPDATE frame for streamID (0 for connection-level).
func (c *Conn) SendWindowUpdate(streamID uint32, increment uint32) error {
	if increment == 0 || increment > maxWindowSize {
		return errors.New("http2: WINDOW_UPDATE increment must be in [1, 0x7FFFFFFF]")
	}
	var payload [4]byte
	binary.BigEndian.PutUint32(payload[:], increment&0x7FFFFFFF)

	c.writeMu.Lock()
	defer c.writeMu.Unlock()
	return WriteFrame(c.rwc, Frame{
		Header: FrameHeader{
			Type:     FrameWindowUpdate,
			StreamID: streamID & 0x7FFFFFFF,
		},
		Payload: payload[:],
	})
}

// SendGoAway sends a GOAWAY frame signaling graceful shutdown.
func (c *Conn) SendGoAway(lastStreamID uint32, errCode uint32) error {
	var payload [8]byte
	binary.BigEndian.PutUint32(payload[0:4], lastStreamID&0x7FFFFFFF)
	binary.BigEndian.PutUint32(payload[4:8], errCode)

	c.writeMu.Lock()
	defer c.writeMu.Unlock()
	return WriteFrame(c.rwc, Frame{
		Header: FrameHeader{
			Type:     FrameGoAway,
			StreamID: 0,
		},
		Payload: payload[:],
	})
}

// NextFrame reads the next frame and applies incoming WINDOW_UPDATE increments to send windows.
func (c *Conn) NextFrame() (Frame, error) {
	f, err := ReadFrame(c.rwc)
	if err != nil {
		return Frame{}, err
	}
	if f.Header.Type == FrameWindowUpdate {
		if len(f.Payload) != 4 {
			return Frame{}, fmt.Errorf("http2: invalid WINDOW_UPDATE payload length %d", len(f.Payload))
		}
		inc := binary.BigEndian.Uint32(f.Payload) & 0x7FFFFFFF
		if inc == 0 {
			return Frame{}, errors.New("http2: WINDOW_UPDATE increment must be > 0")
		}
		c.stateMu.Lock()
		if f.Header.StreamID == 0 {
			if int64(c.connWindow)+int64(inc) > maxWindowSize {
				c.stateMu.Unlock()
				return Frame{}, errors.New("http2: connection flow-control window overflow")
			}
			c.connWindow += int32(inc)
		} else {
			sw := c.streamWinLocked(f.Header.StreamID)
			if int64(sw)+int64(inc) > maxWindowSize {
				c.stateMu.Unlock()
				return Frame{}, errors.New("http2: stream flow-control window overflow")
			}
			c.streamWindows[f.Header.StreamID] = sw + int32(inc)
		}
		c.stateMu.Unlock()
	}
	return f, nil
}

// StreamWindow returns the current outbound flow-control window for streamID.
func (c *Conn) StreamWindow(streamID uint32) int32 {
	c.stateMu.Lock()
	defer c.stateMu.Unlock()
	if w, ok := c.streamWindows[streamID]; ok {
		return w
	}
	return c.initialWindow
}

// ConnWindow returns the current connection-level outbound flow-control window.
func (c *Conn) ConnWindow() int32 {
	c.stateMu.Lock()
	defer c.stateMu.Unlock()
	return c.connWindow
}
