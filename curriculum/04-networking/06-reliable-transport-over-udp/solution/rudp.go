package rudp

import (
	"bytes"
	"encoding/binary"
	"errors"
	"hash/crc32"
	"math"
	"slices"
)

const (
	FlagData byte = 1 << 0
	FlagAck  byte = 1 << 1

	wireHeaderSize = 14 // 4B CRC + 4B Seq + 4B Ack + 1B Flags + 1B SACKLen
)

// PacketLink abstracts an unreliable datagram channel.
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
	sackLen := len(p.SACK)
	if sackLen > 255 {
		sackLen = 255
	}
	buf := make([]byte, wireHeaderSize+sackLen*4+len(p.Payload))
	binary.BigEndian.PutUint32(buf[4:8], p.Seq)
	binary.BigEndian.PutUint32(buf[8:12], p.Ack)
	buf[12] = p.Flags
	buf[13] = byte(sackLen)
	off := wireHeaderSize
	for i := 0; i < sackLen; i++ {
		binary.BigEndian.PutUint32(buf[off:off+4], p.SACK[i])
		off += 4
	}
	copy(buf[off:], p.Payload)
	binary.BigEndian.PutUint32(buf[0:4], crc32.ChecksumIEEE(buf[4:]))
	return buf
}

// DecodePacket parses raw bytes and validates the CRC32 checksum.
func DecodePacket(raw []byte) (Packet, error) {
	if len(raw) < wireHeaderSize {
		return Packet{}, errors.New("rudp: truncated packet")
	}
	expectedCRC := binary.BigEndian.Uint32(raw[0:4])
	if crc32.ChecksumIEEE(raw[4:]) != expectedCRC {
		return Packet{}, errors.New("rudp: CRC mismatch")
	}
	sackLen := int(raw[13])
	off := wireHeaderSize + sackLen*4
	if len(raw) < off {
		return Packet{}, errors.New("rudp: truncated SACK list")
	}
	var sacks []uint32
	if sackLen > 0 {
		sacks = make([]uint32, sackLen)
		for i := 0; i < sackLen; i++ {
			sacks[i] = binary.BigEndian.Uint32(raw[wireHeaderSize+i*4 : wireHeaderSize+(i+1)*4])
		}
	}
	return Packet{
		Seq:     binary.BigEndian.Uint32(raw[4:8]),
		Ack:     binary.BigEndian.Uint32(raw[8:12]),
		Flags:   raw[12],
		SACK:    sacks,
		Payload: bytes.Clone(raw[off:]),
	}, nil
}

// ---------------------------------------------------------------------------
// Jacobson / Karels RTT Estimator
// ---------------------------------------------------------------------------
type RTTEstimator struct {
	initialized bool
	srtt        float64
	rttvar      float64
	rto         float64
	minRTO      float64
	maxRTO      float64
}

// NewRTTEstimator initializes an RTT estimator with initialRTOms.
func NewRTTEstimator(initialRTOms float64) *RTTEstimator {
	if initialRTOms <= 0 {
		initialRTOms = 200
	}
	return &RTTEstimator{
		rto:    initialRTOms,
		minRTO: 30,
		maxRTO: 5000,
	}
}

// Observe incorporates a new RTT sample in milliseconds.
func (r *RTTEstimator) Observe(rttMs float64) {
	if rttMs < 1 {
		rttMs = 1
	}
	if !r.initialized {
		r.initialized = true
		r.srtt = rttMs
		r.rttvar = rttMs / 2.0
	} else {
		const alpha = 0.125
		const beta = 0.25
		r.rttvar = (1.0-beta)*r.rttvar + beta*math.Abs(r.srtt-rttMs)
		r.srtt = (1.0-alpha)*r.srtt + alpha*rttMs
	}
	rto := r.srtt + math.Max(10.0, 4.0*r.rttvar)
	if rto < r.minRTO {
		rto = r.minRTO
	} else if rto > r.maxRTO {
		rto = r.maxRTO
	}
	r.rto = rto
}

func (r *RTTEstimator) Backoff() {
	r.rto = math.Min(r.maxRTO, r.rto*2.0)
}

func (r *RTTEstimator) SRTT() float64 { return r.srtt }
func (r *RTTEstimator) RTO() float64  { return r.rto }

// ---------------------------------------------------------------------------
// AIMD + Slow-Start + Fast Retransmit Congestion Controller
// ---------------------------------------------------------------------------
type CongestionController struct {
	cwnd     float64
	ssthresh float64
}

// NewCongestionController initializes cwnd (packets) and ssthresh.
func NewCongestionController(initialCwnd, initialSsthresh float64) *CongestionController {
	if initialCwnd < 1 {
		initialCwnd = 1
	}
	if initialSsthresh < 2 {
		initialSsthresh = 16
	}
	return &CongestionController{cwnd: initialCwnd, ssthresh: initialSsthresh}
}

func (c *CongestionController) OnAck() {
	if c.cwnd < c.ssthresh {
		c.cwnd += 1.0
	} else {
		c.cwnd += 1.0 / c.cwnd
	}
}

func (c *CongestionController) OnTripleDupAck() {
	c.ssthresh = math.Max(2.0, c.cwnd/2.0)
	c.cwnd = c.ssthresh
}

func (c *CongestionController) OnTimeout() {
	c.ssthresh = math.Max(2.0, c.cwnd/2.0)
	c.cwnd = 1.0
}

func (c *CongestionController) Cwnd() float64     { return c.cwnd }
func (c *CongestionController) Ssthresh() float64 { return c.ssthresh }

// ---------------------------------------------------------------------------
// Sender
// ---------------------------------------------------------------------------
type sentSegment struct {
	seq           uint32
	payload       []byte
	sentAtMs      int64
	acked         bool
	retransmitted bool
}

type Sender struct {
	link            PacketLink
	mss             int
	rtt             *RTTEstimator
	cc              *CongestionController
	pending         [][]byte
	nextEnqueueSeq  uint32
	sendBase        uint32
	inFlight        map[uint32]*sentSegment
	inFlightCount   int
	dupAckCount     int
	retransmissions int
}

// NewSender creates a reliable sender with maximum segment size mss.
func NewSender(link PacketLink, mss int) *Sender {
	if mss <= 0 {
		mss = 1024
	}
	return &Sender{
		link:     link,
		mss:      mss,
		rtt:      NewRTTEstimator(100),
		cc:       NewCongestionController(2, 16),
		inFlight: make(map[uint32]*sentSegment),
	}
}

// Write queues data for transmission.
func (s *Sender) Write(data []byte) {
	for len(data) > 0 {
		end := s.mss
		if end > len(data) {
			end = len(data)
		}
		s.pending = append(s.pending, bytes.Clone(data[:end]))
		data = data[end:]
	}
}

func (s *Sender) sendSegment(seg *sentSegment, nowMs int64, isRetransmit bool) error {
	seg.sentAtMs = nowMs
	if isRetransmit {
		seg.retransmitted = true
		s.retransmissions++
	}
	return s.link.Send(EncodePacket(Packet{
		Seq:     seg.seq,
		Flags:   FlagData,
		Payload: seg.payload,
	}))
}

// Step advances sender timers to nowMs, retransmitting timed-out packets and sending within cwnd.
func (s *Sender) Step(nowMs int64) error {
	rtoMs := int64(s.rtt.RTO())

	var seqs []uint32
	for seq, seg := range s.inFlight {
		if !seg.acked && nowMs-seg.sentAtMs >= rtoMs {
			seqs = append(seqs, seq)
		}
	}
	slices.Sort(seqs)
	if len(seqs) > 0 {
		s.cc.OnTimeout()
		s.rtt.Backoff()
		limit := int(s.cc.Cwnd())
		if limit < 1 {
			limit = 1
		}
		if len(seqs) > limit {
			seqs = seqs[:limit]
		}
		for _, seq := range seqs {
			if err := s.sendSegment(s.inFlight[seq], nowMs, true); err != nil {
				return err
			}
		}
	}

	win := int(s.cc.Cwnd())
	if win < 1 {
		win = 1
	}
	for len(s.pending) > 0 && s.inFlightCount < win {
		chunk := s.pending[0]
		s.pending = s.pending[1:]
		seq := s.nextEnqueueSeq
		s.nextEnqueueSeq++
		seg := &sentSegment{seq: seq, payload: chunk}
		s.inFlight[seq] = seg
		s.inFlightCount++
		if err := s.sendSegment(seg, nowMs, false); err != nil {
			return err
		}
	}
	return nil
}

// OnPacket processes an incoming ACK/SACK packet at nowMs.
func (s *Sender) OnPacket(raw []byte, nowMs int64) error {
	pkt, err := DecodePacket(raw)
	if err != nil {
		return err
	}
	if pkt.Flags&FlagAck == 0 {
		return nil
	}
	if pkt.Ack > s.nextEnqueueSeq {
		return errors.New("rudp: ACK sequence exceeds nextEnqueueSeq")
	}

	for _, sSeq := range pkt.SACK {
		if seg, ok := s.inFlight[sSeq]; ok && !seg.acked {
			seg.acked = true
			s.inFlightCount--
			if !seg.retransmitted {
				s.rtt.Observe(float64(nowMs - seg.sentAtMs))
			}
			s.cc.OnAck()
		}
	}

	if pkt.Ack > s.sendBase {
		for seq := s.sendBase; seq < pkt.Ack; seq++ {
			if seg, ok := s.inFlight[seq]; ok {
				if !seg.acked {
					s.inFlightCount--
					if !seg.retransmitted {
						s.rtt.Observe(float64(nowMs - seg.sentAtMs))
					}
					s.cc.OnAck()
				}
				delete(s.inFlight, seq)
			}
		}
		s.sendBase = pkt.Ack
		s.dupAckCount = 0
		return nil
	}

	if pkt.Ack == s.sendBase {
		if baseSeg, ok := s.inFlight[s.sendBase]; ok && !baseSeg.acked {
			s.dupAckCount++
			if s.dupAckCount == 3 {
				s.cc.OnTripleDupAck()
				return s.sendSegment(baseSeg, nowMs, true)
			}
		}
	}
	return nil
}

func (s *Sender) AllAcked() bool {
	return len(s.pending) == 0 && len(s.inFlight) == 0
}

func (s *Sender) Retransmissions() int {
	return s.retransmissions
}

// ---------------------------------------------------------------------------
// Receiver
// ---------------------------------------------------------------------------
type Receiver struct {
	link        PacketLink
	expectedSeq uint32
	ooo         map[uint32][]byte
	ready       bytes.Buffer
}

// NewReceiver creates a reliable receiver sending ACKs on link.
func NewReceiver(link PacketLink) *Receiver {
	return &Receiver{
		link: link,
		ooo:  make(map[uint32][]byte),
	}
}

// OnPacket processes an incoming DATA packet and emits an ACK/SACK.
func (r *Receiver) OnPacket(raw []byte) error {
	pkt, err := DecodePacket(raw)
	if err != nil {
		return err
	}
	if pkt.Flags&FlagData != 0 {
		if pkt.Seq == r.expectedSeq {
			r.ready.Write(pkt.Payload)
			r.expectedSeq++
			for {
				buf, ok := r.ooo[r.expectedSeq]
				if !ok {
					break
				}
				r.ready.Write(buf)
				delete(r.ooo, r.expectedSeq)
				r.expectedSeq++
			}
		} else if pkt.Seq > r.expectedSeq {
			if _, exists := r.ooo[pkt.Seq]; !exists {
				r.ooo[pkt.Seq] = bytes.Clone(pkt.Payload)
			}
		}
	}

	var sacks []uint32
	for seq := range r.ooo {
		sacks = append(sacks, seq)
	}
	slices.Sort(sacks)
	if len(sacks) > 16 {
		sacks = sacks[:16]
	}

	return r.link.Send(EncodePacket(Packet{
		Ack:   r.expectedSeq,
		Flags: FlagAck,
		SACK:  sacks,
	}))
}

// Read returns and drains all contiguous in-order bytes received so far.
func (r *Receiver) Read() []byte {
	out := bytes.Clone(r.ready.Bytes())
	r.ready.Reset()
	return out
}
