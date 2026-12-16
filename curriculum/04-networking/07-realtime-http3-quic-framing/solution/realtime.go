package realtime

import (
	"bufio"
	"crypto/sha1"
	"encoding/base64"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"math/rand"
	"net"
	"sort"
	"strconv"
	"strings"
	"sync"
)

// WebSocket opcodes (RFC 6455 §5.2).
const (
	OpContinuation byte = 0x0
	OpText         byte = 0x1
	OpBinary       byte = 0x2
	OpClose        byte = 0x8
	OpPing         byte = 0x9
	OpPong         byte = 0xA
)

// MaxFramePayload bounds a single frame payload (1 MiB).
const MaxFramePayload = 1 << 20

var (
	ErrProtocol           = errors.New("websocket protocol error")
	ErrFrameTooLarge      = errors.New("websocket frame too large")
	ErrIncompleteFragment = errors.New("incomplete fragmented message")
	errNotImplemented     = errors.New("TODO: not implemented")
)

const wsGUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

// Frame is one RFC 6455 frame.
type Frame struct {
	FIN     bool
	Opcode  byte
	Payload []byte
	Masked  bool
	MaskKey [4]byte
}

func isControl(op byte) bool { return op >= 0x8 }
func validOpcode(op byte) bool {
	switch op {
	case OpContinuation, OpText, OpBinary, OpClose, OpPing, OpPong:
		return true
	}
	return false
}

// WriteFrame serializes one frame. If mask is true, payload is XORed with maskKey.
func WriteFrame(w io.Writer, fin bool, opcode byte, payload []byte, mask bool, maskKey [4]byte) error {
	if !validOpcode(opcode) {
		return fmt.Errorf("%w: reserved opcode %#x", ErrProtocol, opcode)
	}
	if len(payload) > MaxFramePayload {
		return fmt.Errorf("%w: %d bytes", ErrFrameTooLarge, len(payload))
	}
	if isControl(opcode) {
		if !fin {
			return fmt.Errorf("%w: fragmented control frame", ErrProtocol)
		}
		if len(payload) > 125 {
			return fmt.Errorf("%w: control payload %d > 125", ErrProtocol, len(payload))
		}
	}
	b0 := opcode
	if fin {
		b0 |= 0x80
	}
	var hdr []byte
	maskBit := byte(0)
	if mask {
		maskBit = 0x80
	}
	switch n := len(payload); {
	case n < 126:
		hdr = []byte{b0, maskBit | byte(n)}
	case n <= 0xFFFF:
		hdr = []byte{b0, maskBit | 126, byte(n >> 8), byte(n)}
	default:
		hdr = make([]byte, 10)
		hdr[0] = b0
		hdr[1] = maskBit | 127
		binary.BigEndian.PutUint64(hdr[2:10], uint64(n))
	}
	if mask {
		hdr = append(hdr, maskKey[:]...)
	}
	if _, err := w.Write(hdr); err != nil {
		return err
	}
	if len(payload) == 0 {
		return nil
	}
	out := payload
	if mask {
		out = make([]byte, len(payload))
		for i := range payload {
			out[i] = payload[i] ^ maskKey[i%4]
		}
	}
	_, err := w.Write(out)
	return err
}

// ReadFrame reads one frame. expectMasked=true is the server side (client
// frames MUST be masked); false is the client side (server frames MUST NOT be).
func ReadFrame(r io.Reader, expectMasked bool) (Frame, error) {
	var h [2]byte
	if _, err := io.ReadFull(r, h[:]); err != nil {
		return Frame{}, err
	}
	fin := h[0]&0x80 != 0
	if h[0]&0x70 != 0 {
		return Frame{}, fmt.Errorf("%w: RSV bits set", ErrProtocol)
	}
	opcode := h[0] & 0x0F
	if !validOpcode(opcode) {
		return Frame{}, fmt.Errorf("%w: reserved opcode %#x", ErrProtocol, opcode)
	}
	masked := h[1]&0x80 != 0
	if masked != expectMasked {
		if expectMasked {
			return Frame{}, fmt.Errorf("%w: unmasked client frame", ErrProtocol)
		}
		return Frame{}, fmt.Errorf("%w: masked server frame", ErrProtocol)
	}
	length := uint64(h[1] & 0x7F)
	switch length {
	case 126:
		var b [2]byte
		if _, err := io.ReadFull(r, b[:]); err != nil {
			return Frame{}, err
		}
		length = uint64(binary.BigEndian.Uint16(b[:]))
	case 127:
		var b [8]byte
		if _, err := io.ReadFull(r, b[:]); err != nil {
			return Frame{}, err
		}
		if b[0]&0x80 != 0 {
			return Frame{}, fmt.Errorf("%w: 64-bit length MSB set", ErrProtocol)
		}
		length = binary.BigEndian.Uint64(b[:])
	}
	if length > MaxFramePayload {
		return Frame{}, fmt.Errorf("%w: %d bytes", ErrFrameTooLarge, length)
	}
	if isControl(opcode) {
		if !fin {
			return Frame{}, fmt.Errorf("%w: fragmented control frame", ErrProtocol)
		}
		if length > 125 {
			return Frame{}, fmt.Errorf("%w: control payload %d > 125", ErrProtocol, length)
		}
	}
	f := Frame{FIN: fin, Opcode: opcode, Masked: masked}
	if masked {
		if _, err := io.ReadFull(r, f.MaskKey[:]); err != nil {
			return Frame{}, err
		}
	}
	if length > 0 {
		f.Payload = make([]byte, length)
		if _, err := io.ReadFull(r, f.Payload); err != nil {
			return Frame{}, err
		}
		if masked {
			for i := range f.Payload {
				f.Payload[i] ^= f.MaskKey[i%4]
			}
		}
	} else {
		f.Payload = []byte{}
	}
	return f, nil
}

// AssembleMessage reassembles a fragmented data message from frames.
// Ping/Pong frames interleaved in a fragment are skipped (control handling
// is the connection's job). Returns ErrProtocol for a continuation without
// a start frame or a new data frame mid-fragment, ErrIncompleteFragment if
// FIN never arrives.
func AssembleMessage(frames []Frame) (byte, []byte, error) {
	var opcode byte
	var out []byte
	started := false
	for _, fr := range frames {
		switch fr.Opcode {
		case OpPing, OpPong:
			continue
		case OpText, OpBinary:
			if started {
				return 0, nil, fmt.Errorf("%w: new data frame during fragment", ErrProtocol)
			}
			opcode = fr.Opcode
			started = true
			out = append(out, fr.Payload...)
			if fr.FIN {
				return opcode, out, nil
			}
		case OpContinuation:
			if !started {
				return 0, nil, fmt.Errorf("%w: continuation without start", ErrProtocol)
			}
			out = append(out, fr.Payload...)
			if fr.FIN {
				return opcode, out, nil
			}
		case OpClose:
			if !started {
				return OpClose, fr.Payload, nil
			}
			return 0, nil, fmt.Errorf("%w: close during fragment", ErrProtocol)
		default:
			return 0, nil, fmt.Errorf("%w: bad opcode %#x", ErrProtocol, fr.Opcode)
		}
	}
	if !started {
		return 0, nil, fmt.Errorf("%w: no data frames", ErrProtocol)
	}
	return 0, nil, ErrIncompleteFragment
}

// ComputeAcceptKey returns Sec-WebSocket-Accept for a client key (RFC 6455 §4.2.2).
func ComputeAcceptKey(key string) string {
	h := sha1.Sum([]byte(key + wsGUID))
	return base64.StdEncoding.EncodeToString(h[:])
}

// HeaderContainsToken reports whether a comma-separated header value
// contains token (case-insensitive).
func HeaderContainsToken(value, token string) bool {
	for _, part := range strings.Split(value, ",") {
		if strings.EqualFold(strings.TrimSpace(part), token) {
			return true
		}
	}
	return false
}

// ValidateHandshake checks upgrade headers (keys lowercased).
func ValidateHandshake(headers map[string]string) error {
	if !HeaderContainsToken(headers["upgrade"], "websocket") {
		return fmt.Errorf("%w: missing Upgrade: websocket", ErrProtocol)
	}
	if !HeaderContainsToken(headers["connection"], "upgrade") {
		return fmt.Errorf("%w: missing Connection: upgrade", ErrProtocol)
	}
	key := headers["sec-websocket-key"]
	if key == "" {
		return fmt.Errorf("%w: missing Sec-WebSocket-Key", ErrProtocol)
	}
	raw, err := base64.StdEncoding.DecodeString(key)
	if err != nil || len(raw) != 16 {
		return fmt.Errorf("%w: invalid Sec-WebSocket-Key", ErrProtocol)
	}
	if v := headers["sec-websocket-version"]; v != "13" {
		return fmt.Errorf("%w: unsupported websocket version %q", ErrProtocol, v)
	}
	return nil
}

// BuildHandshakeResponse builds the 101 Switching Protocols response.
func BuildHandshakeResponse(key string) []byte {
	return []byte("HTTP/1.1 101 Switching Protocols\r\n" +
		"Upgrade: websocket\r\n" +
		"Connection: Upgrade\r\n" +
		"Sec-WebSocket-Accept: " + ComputeAcceptKey(key) + "\r\n\r\n")
}

func readHTTPHead(br *bufio.Reader) (string, map[string]string, error) {
	first, err := br.ReadString('\n')
	if err != nil {
		return "", nil, err
	}
	first = strings.TrimRight(first, "\r\n")
	headers := map[string]string{}
	for i := 0; i < 100; i++ {
		line, err := br.ReadString('\n')
		if err != nil {
			return "", nil, err
		}
		line = strings.TrimRight(line, "\r\n")
		if line == "" {
			return first, headers, nil
		}
		k, v, ok := strings.Cut(line, ":")
		if !ok {
			return "", nil, fmt.Errorf("%w: malformed header %q", ErrProtocol, line)
		}
		headers[strings.ToLower(strings.TrimSpace(k))] = strings.TrimSpace(v)
	}
	return "", nil, fmt.Errorf("%w: too many headers", ErrProtocol)
}

// WSConn is a WebSocket connection over a raw net.Conn.
type WSConn struct {
	conn    net.Conn
	br      *bufio.Reader
	server  bool
	maskKey [4]byte
}

// ServeWebSocket performs the server-side opening handshake on conn.
func ServeWebSocket(conn net.Conn) (*WSConn, error) {
	br := bufio.NewReader(conn)
	line, headers, err := readHTTPHead(br)
	if err != nil {
		return nil, err
	}
	parts := strings.Fields(line)
	if len(parts) != 3 || !strings.HasPrefix(parts[2], "HTTP/") {
		return nil, fmt.Errorf("%w: bad request line %q", ErrProtocol, line)
	}
	if !strings.EqualFold(parts[0], "GET") {
		return nil, fmt.Errorf("%w: handshake must be GET", ErrProtocol)
	}
	if err := ValidateHandshake(headers); err != nil {
		return nil, err
	}
	if _, err := conn.Write(BuildHandshakeResponse(headers["sec-websocket-key"])); err != nil {
		return nil, err
	}
	return &WSConn{conn: conn, br: br, server: true}, nil
}

// DialWebSocket performs the client-side opening handshake on conn.
func DialWebSocket(conn net.Conn, key string, maskKey [4]byte) (*WSConn, error) {
	req := "GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n" +
		"Sec-WebSocket-Key: " + key + "\r\nSec-WebSocket-Version: 13\r\n\r\n"
	if _, err := conn.Write([]byte(req)); err != nil {
		return nil, err
	}
	br := bufio.NewReader(conn)
	line, headers, err := readHTTPHead(br)
	if err != nil {
		return nil, err
	}
	parts := strings.Fields(line)
	if len(parts) < 2 || parts[1] != "101" {
		return nil, fmt.Errorf("%w: expected 101, got %q", ErrProtocol, line)
	}
	if want := ComputeAcceptKey(key); headers["sec-websocket-accept"] != want {
		return nil, fmt.Errorf("%w: bad Sec-WebSocket-Accept", ErrProtocol)
	}
	return &WSConn{conn: conn, br: br, server: false, maskKey: maskKey}, nil
}

func (w *WSConn) expectMasked() bool { return w.server }
func (w *WSConn) shouldMask() bool   { return !w.server }

// ReadMessage returns one complete (reassembled) message. Ping is answered
// with Pong automatically; Pong is consumed silently. A Close frame returns
// (OpClose, payload, nil).
func (w *WSConn) ReadMessage() (byte, []byte, error) {
	var opcode byte
	var out []byte
	started := false
	for {
		fr, err := ReadFrame(w.br, w.expectMasked())
		if err != nil {
			return 0, nil, err
		}
		switch fr.Opcode {
		case OpPing:
			if err := w.WritePong(fr.Payload); err != nil {
				return 0, nil, err
			}
			continue
		case OpPong:
			continue
		case OpClose:
			if started {
				return 0, nil, fmt.Errorf("%w: close during fragment", ErrProtocol)
			}
			return OpClose, fr.Payload, nil
		case OpText, OpBinary:
			if started {
				return 0, nil, fmt.Errorf("%w: new data frame during fragment", ErrProtocol)
			}
			opcode = fr.Opcode
			started = true
			out = append(out, fr.Payload...)
			if fr.FIN {
				return opcode, out, nil
			}
		case OpContinuation:
			if !started {
				return 0, nil, fmt.Errorf("%w: continuation without start", ErrProtocol)
			}
			out = append(out, fr.Payload...)
			if fr.FIN {
				return opcode, out, nil
			}
		}
	}
}

// WriteMessage sends one unfragmented text/binary message.
func (w *WSConn) WriteMessage(opcode byte, payload []byte) error {
	if opcode != OpText && opcode != OpBinary {
		return fmt.Errorf("%w: WriteMessage opcode %#x", ErrProtocol, opcode)
	}
	return WriteFrame(w.conn, true, opcode, payload, w.shouldMask(), w.maskKey)
}

// WritePing sends a ping control frame.
func (w *WSConn) WritePing(payload []byte) error {
	return WriteFrame(w.conn, true, OpPing, payload, w.shouldMask(), w.maskKey)
}

// WritePong sends a pong control frame.
func (w *WSConn) WritePong(payload []byte) error {
	return WriteFrame(w.conn, true, OpPong, payload, w.shouldMask(), w.maskKey)
}

// WriteClose sends a close control frame.
func (w *WSConn) WriteClose(payload []byte) error {
	return WriteFrame(w.conn, true, OpClose, payload, w.shouldMask(), w.maskKey)
}

// Close closes the underlying connection.
func (w *WSConn) Close() error { return w.conn.Close() }

// --- Server-Sent Events ---

// SSEEvent is one eventstream block.
type SSEEvent struct {
	ID       string
	Event    string
	Data     string
	Retry    int
	RetrySet bool
}

// EncodeSSE writes one event block terminated by a blank line.
func EncodeSSE(w io.Writer, ev SSEEvent) error {
	if strings.ContainsAny(ev.ID, "\r\n\x00") {
		return fmt.Errorf("sse: invalid id %q", ev.ID)
	}
	if strings.ContainsAny(ev.Event, "\r\n") {
		return fmt.Errorf("sse: invalid event %q", ev.Event)
	}
	if ev.RetrySet && ev.Retry < 0 {
		return fmt.Errorf("sse: negative retry %d", ev.Retry)
	}
	var b strings.Builder
	if ev.ID != "" {
		b.WriteString("id: " + ev.ID + "\n")
	}
	if ev.Event != "" {
		b.WriteString("event: " + ev.Event + "\n")
	}
	if ev.RetrySet {
		b.WriteString("retry: " + strconv.Itoa(ev.Retry) + "\n")
	}
	if ev.Data != "" || (ev.ID == "" && ev.Event == "" && !ev.RetrySet) {
		for _, line := range strings.Split(ev.Data, "\n") {
			b.WriteString("data: " + line + "\n")
		}
	}
	b.WriteString("\n")
	_, err := io.WriteString(w, b.String())
	return err
}

// EncodeHeartbeat writes a comment-only heartbeat block.
func EncodeHeartbeat(w io.Writer) error {
	_, err := io.WriteString(w, ": heartbeat\n\n")
	return err
}

// SSEDecoder streams SSEEvents from a reader.
type SSEDecoder struct {
	br     *bufio.Reader
	lastID string
	retry  int
}

// NewSSEDecoder wraps r.
func NewSSEDecoder(r io.Reader) *SSEDecoder {
	return &SSEDecoder{br: bufio.NewReader(r)}
}

// LastID returns the most recent valid id ("" if none).
func (d *SSEDecoder) LastID() string { return d.lastID }

// Retry returns the most recent valid retry in ms (0 if none seen).
func (d *SSEDecoder) Retry() int { return d.retry }

// Next returns the next event, skipping comment/heartbeat-only blocks.
// Returns io.EOF when the stream ends with no complete event pending.
func (d *SSEDecoder) Next() (SSEEvent, error) {
	for {
		ev := SSEEvent{Event: "message"}
		var dataLines []string
		sawField := false
		blockDone := false
		eof := false
		for !blockDone {
			line, err := d.br.ReadString('\n')
			if err != nil && len(line) == 0 {
				if err == io.EOF {
					eof = true
					break
				}
				return SSEEvent{}, err
			}
			line = strings.TrimRight(line, "\r\n")
			if line == "" {
				blockDone = true
				break
			}
			if strings.HasPrefix(line, ":") {
				continue // comment / heartbeat
			}
			name, value, _ := strings.Cut(line, ":")
			value = strings.TrimPrefix(value, " ")
			sawField = true
			switch name {
			case "data":
				dataLines = append(dataLines, value)
			case "event":
				ev.Event = value
			case "id":
				if !strings.ContainsRune(value, '\x00') {
					ev.ID = value
					d.lastID = value
				}
			case "retry":
				if n, err := strconv.Atoi(value); err == nil && n >= 0 {
					ev.Retry = n
					ev.RetrySet = true
					d.retry = n
				}
			default:
				// ignore unknown fields
			}
			if err == io.EOF {
				eof = true
				blockDone = true
			}
		}
		if eof && !sawField {
			return SSEEvent{}, io.EOF
		}
		if !sawField {
			// heartbeat/comment-only block: skip unless EOF
			if eof {
				return SSEEvent{}, io.EOF
			}
			continue
		}
		ev.Data = strings.Join(dataLines, "\n")
		return ev, nil
	}
}

// --- QUIC-style independent streams ---

// Packet is one chunk of one stream on the shared lossy channel.
type Packet struct {
	StreamID uint64
	Seq      int
	Offset   int
	Payload  []byte
	FIN      bool
}

// SplitStream chunks data into packets of chunk bytes for one stream.
func SplitStream(streamID uint64, data []byte, chunk int) ([]Packet, error) {
	if chunk <= 0 {
		return nil, errors.New("chunk must be > 0")
	}
	if len(data) == 0 {
		return []Packet{{StreamID: streamID, Seq: 0, Offset: 0, Payload: []byte{}, FIN: true}}, nil
	}
	var pkts []Packet
	for i, off := 0, 0; off < len(data); i, off = i+1, off+chunk {
		end := off + chunk
		if end > len(data) {
			end = len(data)
		}
		payload := append([]byte(nil), data[off:end]...)
		pkts = append(pkts, Packet{StreamID: streamID, Seq: i, Offset: off, Payload: payload, FIN: end == len(data)})
	}
	return pkts, nil
}

type streamState struct {
	buffered map[int][]byte
	next     int
	delivered []byte
	finSeq   int
	hasFIN   bool
	maxSeq   int
	seen     bool
}

// Reassembler buffers packets per stream and delivers each stream's
// contiguous prefix independently, so a hole in one stream never blocks
// another — the QUIC property this lesson models.
type Reassembler struct {
	mu      sync.Mutex
	streams map[uint64]*streamState
}

// NewReassembler creates an empty reassembler.
func NewReassembler() *Reassembler {
	return &Reassembler{streams: map[uint64]*streamState{}}
}

// Receive buffers one packet (out-of-order and duplicates tolerated).
func (r *Reassembler) Receive(p Packet) error {
	if p.Seq < 0 {
		return errors.New("negative seq")
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	st, ok := r.streams[p.StreamID]
	if !ok {
		st = &streamState{buffered: map[int][]byte{}, finSeq: -1}
		r.streams[p.StreamID] = st
	}
	st.seen = true
	if p.Seq > st.maxSeq {
		st.maxSeq = p.Seq
	}
	if p.FIN {
		st.hasFIN = true
		st.finSeq = p.Seq
	}
	if p.Seq < st.next {
		return nil // already delivered duplicate
	}
	if _, dup := st.buffered[p.Seq]; !dup {
		st.buffered[p.Seq] = append([]byte(nil), p.Payload...)
	}
	for {
		payload, ok := st.buffered[st.next]
		if !ok {
			break
		}
		delete(st.buffered, st.next)
		st.delivered = append(st.delivered, payload...)
		st.next++
	}
	return nil
}

// ReadStream returns a copy of the contiguous delivered prefix.
func (r *Reassembler) ReadStream(id uint64) []byte {
	r.mu.Lock()
	defer r.mu.Unlock()
	st, ok := r.streams[id]
	if !ok {
		return nil
	}
	return append([]byte(nil), st.delivered...)
}

// StreamComplete reports whether FIN arrived and every seq up to it was delivered.
func (r *Reassembler) StreamComplete(id uint64) bool {
	r.mu.Lock()
	defer r.mu.Unlock()
	st, ok := r.streams[id]
	if !ok || !st.hasFIN {
		return false
	}
	return st.next > st.finSeq
}

// MissingSeqs lists seqs below the highest seen (or FIN seq) not yet delivered.
func (r *Reassembler) MissingSeqs(id uint64) []int {
	r.mu.Lock()
	defer r.mu.Unlock()
	st, ok := r.streams[id]
	if !ok {
		return nil
	}
	hi := st.maxSeq
	if st.hasFIN && st.finSeq > hi {
		hi = st.finSeq
	}
	var missing []int
	for s := rStart(st); s <= hi; s++ {
		if s < st.next {
			continue
		}
		if _, ok := st.buffered[s]; !ok {
			missing = append(missing, s)
		}
	}
	return missing
}

func rStart(st *streamState) int { return st.next }

// LossyChannel drops packets pseudo-randomly with a seeded PRNG.
type LossyChannel struct {
	mu       sync.Mutex
	rng      *rand.Rand
	dropRate float64
	dropped  []Packet
}

// NewLossyChannel creates a channel dropping each packet with probability
// dropRate (clamped to [0,1]); seed makes the sequence deterministic.
func NewLossyChannel(seed int64, dropRate float64) *LossyChannel {
	if dropRate < 0 {
		dropRate = 0
	}
	if dropRate > 1 {
		dropRate = 1
	}
	return &LossyChannel{rng: rand.New(rand.NewSource(seed)), dropRate: dropRate}
}

// Send reports whether the packet survived; dropped packets are recorded.
func (c *LossyChannel) Send(p Packet) bool {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.rng.Float64() < c.dropRate {
		c.dropped = append(c.dropped, p)
		return false
	}
	return true
}

// SendAll returns the surviving packets in order.
func (c *LossyChannel) SendAll(pkts []Packet) []Packet {
	var out []Packet
	for _, p := range pkts {
		if c.Send(p) {
			out = append(out, p)
		}
	}
	return out
}

// Dropped returns a copy of dropped packets in drop order.
func (c *LossyChannel) Dropped() []Packet {
	c.mu.Lock()
	defer c.mu.Unlock()
	return append([]Packet(nil), c.dropped...)
}

// SimulateStreams splits every stream, interleaves packets round-robin by
// seq (all streams' seq 0, then seq 1, ...), drops packets for which drop
// returns true (nil drops none), and feeds survivors to a Reassembler.
// It returns each stream's contiguous delivered prefix and completeness.
func SimulateStreams(streams map[uint64][]byte, chunk int, drop func(Packet) bool) (map[uint64][]byte, map[uint64]bool, error) {
	ids := make([]uint64, 0, len(streams))
	for id := range streams {
		ids = append(ids, id)
	}
	sort.Slice(ids, func(i, j int) bool { return ids[i] < ids[j] })
	byStream := map[uint64][]Packet{}
	maxSeq := -1
	for _, id := range ids {
		pkts, err := SplitStream(id, streams[id], chunk)
		if err != nil {
			return nil, nil, err
		}
		byStream[id] = pkts
		if len(pkts)-1 > maxSeq {
			maxSeq = len(pkts) - 1
		}
	}
	ra := NewReassembler()
	for seq := 0; seq <= maxSeq; seq++ {
		for _, id := range ids {
			pkts := byStream[id]
			if seq >= len(pkts) {
				continue
			}
			p := pkts[seq]
			if drop != nil && drop(p) {
				continue
			}
			if err := ra.Receive(p); err != nil {
				return nil, nil, err
			}
		}
	}
	delivered := map[uint64][]byte{}
	complete := map[uint64]bool{}
	for _, id := range ids {
		data := ra.ReadStream(id)
		if data == nil {
			data = []byte{}
		}
		delivered[id] = data
		complete[id] = ra.StreamComplete(id)
	}
	return delivered, complete, nil
}
