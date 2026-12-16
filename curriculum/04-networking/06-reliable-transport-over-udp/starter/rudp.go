package rudp

import "errors"

const (
	FlagData byte = 1 << 0
	FlagAck  byte = 1 << 1
)

var errNotImplemented = errors.New("TODO: not implemented")

// PacketLink abstracts an unreliable datagram channel (e.g., UDP socket or simulator).
type PacketLink interface {
	Send(pkt []byte) error
}

// Packet is a reliable-UDP protocol datagram.
type Packet struct {
	Seq     uint32
	Ack     uint32
	Flags   byte
	SACK    []uint32
	Payload []byte
}

// EncodePacket serializes Packet with a CRC32 checksum.
func EncodePacket(p Packet) []byte {
	return nil
}

// DecodePacket parses raw bytes and validates the CRC32 checksum.
func DecodePacket(raw []byte) (Packet, error) {
	return Packet{}, errNotImplemented
}

// RTTEstimator implements Jacobson/Karels SRTT and RTO estimation (in milliseconds).
type RTTEstimator struct{}

// NewRTTEstimator initializes an RTT estimator with initialRTOms (e.g. 200ms).
func NewRTTEstimator(initialRTOms float64) *RTTEstimator {
	return &RTTEstimator{}
}

// Observe incorporates a new RTT sample in milliseconds.
func (r *RTTEstimator) Observe(rttMs float64) {}

// SRTT returns the smoothed RTT estimate in milliseconds.
func (r *RTTEstimator) SRTT() float64 {
	return 0
}

// RTO returns the current retransmission timeout in milliseconds.
func (r *RTTEstimator) RTO() float64 {
	return 0
}

// CongestionController implements TCP-style slow-start, AIMD, and fast retransmit.
type CongestionController struct{}

// NewCongestionController initializes cwnd (packets) and ssthresh.
func NewCongestionController(initialCwnd, initialSsthresh float64) *CongestionController {
	return &CongestionController{}
}

// OnAck updates cwnd for a newly acknowledged segment.
func (c *CongestionController) OnAck() {}

// OnTripleDupAck handles fast retransmit multiplicative decrease.
func (c *CongestionController) OnTripleDupAck() {}

// OnTimeout handles RTO expiration.
func (c *CongestionController) OnTimeout() {}

// Cwnd returns the current congestion window in packets.
func (c *CongestionController) Cwnd() float64 { return 0 }

// Ssthresh returns the slow-start threshold in packets.
func (c *CongestionController) Ssthresh() float64 { return 0 }

// Sender chunks data into MSS segments and transmits reliably over link.
type Sender struct{}

// NewSender creates a reliable sender with maximum segment size mss.
func NewSender(link PacketLink, mss int) *Sender {
	return &Sender{}
}

// Write queues data for transmission.
func (s *Sender) Write(data []byte) {}

// Step advances sender timers to nowMs, retransmitting timed-out packets and sending within cwnd.
func (s *Sender) Step(nowMs int64) error {
	return errNotImplemented
}

// OnPacket processes an incoming ACK/SACK packet at nowMs.
func (s *Sender) OnPacket(raw []byte, nowMs int64) error {
	return errNotImplemented
}

// AllAcked returns true when all queued data has been acknowledged.
func (s *Sender) AllAcked() bool {
	return false
}

// Retransmissions returns the total number of retransmitted packets.
func (s *Sender) Retransmissions() int {
	return 0
}

// Receiver reassembles out-of-order segments and sends cumulative + SACK ACKs.
type Receiver struct{}

// NewReceiver creates a reliable receiver sending ACKs on link.
func NewReceiver(link PacketLink) *Receiver {
	return &Receiver{}
}

// OnPacket processes an incoming DATA packet and emits an ACK/SACK.
func (r *Receiver) OnPacket(raw []byte) error {
	return errNotImplemented
}

// Read returns and drains all contiguous in-order bytes received so far.
func (r *Receiver) Read() []byte {
	return nil
}
