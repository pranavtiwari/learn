package realtime

import (
	"errors"
	"io"
	"net"
)

const (
	OpContinuation byte = 0x0
	OpText         byte = 0x1
	OpBinary       byte = 0x2
	OpClose        byte = 0x8
	OpPing         byte = 0x9
	OpPong         byte = 0xA
)

const MaxFramePayload = 1 << 20

var (
	ErrProtocol           = errors.New("websocket protocol error")
	ErrFrameTooLarge      = errors.New("websocket frame too large")
	ErrIncompleteFragment = errors.New("incomplete fragmented message")
	errNotImplemented     = errors.New("TODO: not implemented")
)

const wsGUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

var _ = wsGUID

type Frame struct {
	FIN     bool
	Opcode  byte
	Payload []byte
	Masked  bool
	MaskKey [4]byte
}

func WriteFrame(w io.Writer, fin bool, opcode byte, payload []byte, mask bool, maskKey [4]byte) error {
	return errNotImplemented
}
func ReadFrame(r io.Reader, expectMasked bool) (Frame, error) { return Frame{}, errNotImplemented }
func AssembleMessage(frames []Frame) (byte, []byte, error)   { return 0, nil, errNotImplemented }
func ComputeAcceptKey(key string) string                      { return "" }
func HeaderContainsToken(value, token string) bool            { return false }
func ValidateHandshake(headers map[string]string) error       { return errNotImplemented }
func BuildHandshakeResponse(key string) []byte                { return nil }

type WSConn struct{}

func ServeWebSocket(conn net.Conn) (*WSConn, error)                 { return nil, errNotImplemented }
func DialWebSocket(conn net.Conn, key string, maskKey [4]byte) (*WSConn, error) {
	return nil, errNotImplemented
}
func (w *WSConn) ReadMessage() (byte, []byte, error)      { return 0, nil, errNotImplemented }
func (w *WSConn) WriteMessage(opcode byte, payload []byte) error { return errNotImplemented }
func (w *WSConn) WritePing(payload []byte) error          { return errNotImplemented }
func (w *WSConn) WritePong(payload []byte) error          { return errNotImplemented }
func (w *WSConn) WriteClose(payload []byte) error         { return errNotImplemented }
func (w *WSConn) Close() error                            { return errNotImplemented }

type SSEEvent struct {
	ID       string
	Event    string
	Data     string
	Retry    int
	RetrySet bool
}

func EncodeSSE(w io.Writer, ev SSEEvent) error { return errNotImplemented }
func EncodeHeartbeat(w io.Writer) error        { return errNotImplemented }

type SSEDecoder struct{}

func NewSSEDecoder(r io.Reader) *SSEDecoder         { return &SSEDecoder{} }
func (d *SSEDecoder) Next() (SSEEvent, error)       { return SSEEvent{}, errNotImplemented }
func (d *SSEDecoder) LastID() string                { return "" }
func (d *SSEDecoder) Retry() int                    { return 0 }

type Packet struct {
	StreamID uint64
	Seq      int
	Offset   int
	Payload  []byte
	FIN      bool
}

func SplitStream(streamID uint64, data []byte, chunk int) ([]Packet, error) {
	return nil, errNotImplemented
}

type Reassembler struct{}

func NewReassembler() *Reassembler                        { return &Reassembler{} }
func (r *Reassembler) Receive(p Packet) error             { return errNotImplemented }
func (r *Reassembler) ReadStream(id uint64) []byte        { return nil }
func (r *Reassembler) StreamComplete(id uint64) bool      { return false }
func (r *Reassembler) MissingSeqs(id uint64) []int        { return nil }

type LossyChannel struct{}

func NewLossyChannel(seed int64, dropRate float64) *LossyChannel { return &LossyChannel{} }
func (c *LossyChannel) Send(p Packet) bool                       { return false }
func (c *LossyChannel) SendAll(pkts []Packet) []Packet           { return nil }
func (c *LossyChannel) Dropped() []Packet                        { return nil }

func SimulateStreams(streams map[uint64][]byte, chunk int, drop func(Packet) bool) (map[uint64][]byte, map[uint64]bool, error) {
	return nil, nil, errNotImplemented
}
