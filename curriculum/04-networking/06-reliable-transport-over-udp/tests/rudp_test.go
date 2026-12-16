package rudp

import (
	"bytes"
	"encoding/binary"
	"hash/crc32"
	"math"
	"math/rand"
	"testing"
)

type linkFunc func([]byte) error

func (f linkFunc) Send(p []byte) error { return f(p) }

func TestWireCodecCRCAndExactRFC6298RTTAndCongestion(t *testing.T) {
	pkt := Packet{
		Seq:     42,
		Ack:     10,
		Flags:   FlagData | FlagAck,
		SACK:    []uint32{12, 15},
		Payload: []byte("rudp-payload"),
	}
	raw := EncodePacket(pkt)
	dec, err := DecodePacket(raw)
	if err != nil {
		t.Fatalf("DecodePacket failed: %v", err)
	}
	if dec.Seq != 42 || dec.Ack != 10 || len(dec.SACK) != 2 || string(dec.Payload) != "rudp-payload" {
		t.Fatalf("DecodePacket mismatch: %+v", dec)
	}

	corrupt := bytes.Clone(raw)
	corrupt[len(corrupt)-1] ^= 0xFF
	if _, err := DecodePacket(corrupt); err == nil {
		t.Fatal("expected CRC mismatch error on corrupted packet")
	}

	// Truncated header & truncated SACK list (with valid CRC over truncated payload).
	if _, err := DecodePacket(raw[:8]); err == nil {
		t.Fatal("expected error on truncated wire packet")
	}
	badSack := make([]byte, 14)
	badSack[12] = FlagAck
	badSack[13] = 3 // claims 3 SACKs (12 bytes) that aren't present
	binary.BigEndian.PutUint32(badSack[0:4], crc32.ChecksumIEEE(badSack[4:]))
	if _, err := DecodePacket(badSack); err == nil {
		t.Fatal("expected error on truncated SACK list")
	}

	// Exact RFC 6298 SRTT / RTO calculations & [30, 5000] clamping.
	rtt := NewRTTEstimator(200)
	rtt.Observe(40)
	// First sample: srtt=40, rttvar=20, rto = 40 + max(10, 80) = 120.
	if math.Abs(rtt.SRTT()-40) > 1e-6 || math.Abs(rtt.RTO()-120) > 1e-6 {
		t.Fatalf("first sample got srtt=%v rto=%v, want 40 and 120", rtt.SRTT(), rtt.RTO())
	}
	rtt.Observe(80)
	// rttvar = 0.75*20 + 0.25*|40-80| = 25; srtt = 0.875*40 + 0.125*80 = 45; rto = 45 + 100 = 145.
	if math.Abs(rtt.SRTT()-45) > 1e-6 || math.Abs(rtt.RTO()-145) > 1e-6 {
		t.Fatalf("second sample got srtt=%v rto=%v, want 45 and 145", rtt.SRTT(), rtt.RTO())
	}

	rttMin := NewRTTEstimator(200)
	rttMin.Observe(1)
	if math.Abs(rttMin.RTO()-30) > 1e-6 {
		t.Fatalf("expected minRTO clamp 30, got %v", rttMin.RTO())
	}
	rttMax := NewRTTEstimator(200)
	rttMax.Observe(4000)
	if math.Abs(rttMax.RTO()-5000) > 1e-6 {
		t.Fatalf("expected maxRTO clamp 5000, got %v", rttMax.RTO())
	}

	cc := NewCongestionController(2, 4)
	cc.OnAck()
	cc.OnAck()
	if cc.Cwnd() != 4 {
		t.Fatalf("expected cwnd=4 after 2 slow-start acks, got %v", cc.Cwnd())
	}
	cc.OnAck()
	if math.Abs(cc.Cwnd()-4.25) > 0.01 {
		t.Fatalf("expected AIMD cwnd=4.25, got %v", cc.Cwnd())
	}
	cc.OnTripleDupAck()
	if cc.Ssthresh() < 2 || cc.Cwnd() != cc.Ssthresh() {
		t.Fatalf("expected fast recovery cwnd==ssthresh, got cwnd=%v ssthresh=%v", cc.Cwnd(), cc.Ssthresh())
	}
	cc.OnTimeout()
	if cc.Cwnd() != 1 {
		t.Fatalf("expected cwnd=1 after timeout, got %v", cc.Cwnd())
	}
}

func TestFastRetransmitSACKAndBogusAckRejection(t *testing.T) {
	var sent []Packet
	sender := NewSender(linkFunc(func(raw []byte) error {
		p, err := DecodePacket(raw)
		if err != nil {
			return err
		}
		sent = append(sent, p)
		return nil
	}), 4)

	var acks [][]byte
	receiver := NewReceiver(linkFunc(func(raw []byte) error {
		acks = append(acks, bytes.Clone(raw))
		return nil
	}))

	// Queue 6 segments: seq 0..5.
	sender.Write([]byte("AAAABBBBCCCCDDDDEEEEFFFF"))
	// Step 1 at t=0 sends seq 0, 1 (initial cwnd=2).
	if err := sender.Step(0); err != nil {
		t.Fatal(err)
	}
	// Deliver seq 0 and 1 so cwnd grows to 4 (2 slow-start ACKs).
	for _, p := range sent {
		if err := receiver.OnPacket(EncodePacket(p)); err != nil {
			t.Fatal(err)
		}
	}
	sent = nil
	for _, ack := range acks {
		if err := sender.OnPacket(ack, 10); err != nil {
			t.Fatal(err)
		}
	}
	acks = nil

	// Bogus ACK beyond nextEnqueueSeq must be rejected cleanly.
	bogusAck := EncodePacket(Packet{Ack: 9999, Flags: FlagAck})
	if err := sender.OnPacket(bogusAck, 10); err == nil {
		t.Fatal("expected error for bogus Ack > nextEnqueueSeq")
	}

	// Step at t=10 sends seq 2, 3, 4, 5 (cwnd=4).
	if err := sender.Step(10); err != nil {
		t.Fatal(err)
	}
	if len(sent) != 4 {
		t.Fatalf("expected 4 segments sent, got %d", len(sent))
	}

	// Drop seq 2; deliver seq 3, 4, 5 -> 3 duplicate ACKs (Ack=2, SACK=[3], [3,4], [3,4,5]).
	for _, p := range sent[1:] {
		if err := receiver.OnPacket(EncodePacket(p)); err != nil {
			t.Fatal(err)
		}
	}
	sent = nil
	for _, ack := range acks {
		if err := sender.OnPacket(ack, 20); err != nil {
			t.Fatal(err)
		}
	}
	acks = nil

	// Triple dup ACK must trigger Fast Retransmit of seq 2 BEFORE RTO (at t=20)!
	if sender.Retransmissions() != 1 || len(sent) != 1 || sent[0].Seq != 2 {
		t.Fatalf("expected immediate fast retransmit of seq 2, got retrans=%d sent=%+v", sender.Retransmissions(), sent)
	}

	// Advance past RTO without delivering seq 2 yet: SACKed segments 3, 4, 5 must NOT be retransmitted!
	sent = nil
	if err := sender.Step(200); err != nil {
		t.Fatal(err)
	}
	for _, p := range sent {
		if p.Seq != 2 {
			t.Fatalf("expected SACKed segment %d not to be retransmitted", p.Seq)
		}
	}
}

func TestKarnsAlgorithmAndRTOBackoff(t *testing.T) {
	var sent []Packet
	sender := NewSender(linkFunc(func(raw []byte) error {
		p, err := DecodePacket(raw)
		if err != nil {
			return err
		}
		sent = append(sent, p)
		return nil
	}), 4)

	sender.Write([]byte("AAAABBBBCCCC"))
	// Send seq 0, 1 at t=0.
	if err := sender.Step(0); err != nil {
		t.Fatal(err)
	}
	// ACK seq 0 at t=20 -> RTT=20ms -> srtt=20, rttvar=10, rto=60ms.
	if err := sender.OnPacket(EncodePacket(Packet{Ack: 1, Flags: FlagAck}), 20); err != nil {
		t.Fatal(err)
	}

	// Drop seq 1; step at t=60 triggers RTO retransmit of seq 1 and backs off RTO from 60 -> 120ms.
	sent = nil
	if err := sender.Step(60); err != nil {
		t.Fatal(err)
	}
	if len(sent) != 1 || sent[0].Seq != 1 || sender.Retransmissions() != 1 {
		t.Fatalf("expected RTO retransmit of seq 1 at t=60, got %+v", sent)
	}

	// Stepping at t=150 (only 90ms after t=60 < backed-off 120ms RTO) must NOT retransmit again.
	sent = nil
	if err := sender.Step(150); err != nil {
		t.Fatal(err)
	}
	if len(sent) != 0 {
		t.Fatalf("expected exponential RTO backoff (120ms) to suppress retransmit at t=150, got %+v", sent)
	}

	// ACK retransmitted seq 1 much later at t=600 (540ms after retransmission).
	// Karn's algorithm must exclude this sample so RTO stays 120ms (not jumping to ~600ms!).
	if err := sender.OnPacket(EncodePacket(Packet{Ack: 2, Flags: FlagAck}), 600); err != nil {
		t.Fatal(err)
	}
	// Send seq 2 at t=600.
	sent = nil
	if err := sender.Step(600); err != nil {
		t.Fatal(err)
	}
	if len(sent) != 1 || sent[0].Seq != 2 {
		t.Fatalf("expected seq 2 sent at t=600, got %+v", sent)
	}
	// At t=600+150=750 (>= backed-off 120ms RTO, << polluted ~600ms RTO), seq 2 must retransmit.
	sent = nil
	if err := sender.Step(750); err != nil {
		t.Fatal(err)
	}
	if len(sent) != 1 || sent[0].Seq != 2 {
		t.Fatalf("Karn's algorithm violated: expected seq 2 retransmit at t=750, got %+v", sent)
	}
}

func TestReliableTransferOverLossyReorderingLink(t *testing.T) {
	rng := rand.New(rand.NewSource(42))

	type scheduledPkt struct {
		deliverAt int64
		data      []byte
		toRecv    bool
	}
	var wire []*scheduledPkt
	var nowMs int64

	enqueue := func(raw []byte, toRecv bool) {
		if rng.Intn(100) < 15 {
			return
		}
		delay := int64(10)
		if rng.Intn(100) < 20 {
			delay = int64(5 + rng.Intn(40))
		}
		wire = append(wire, &scheduledPkt{deliverAt: nowMs + delay, data: bytes.Clone(raw), toRecv: toRecv})
		if rng.Intn(100) < 10 {
			wire = append(wire, &scheduledPkt{deliverAt: nowMs + delay + 5, data: bytes.Clone(raw), toRecv: toRecv})
		}
	}

	sender := NewSender(linkFunc(func(p []byte) error {
		enqueue(p, true)
		return nil
	}), 512)
	receiver := NewReceiver(linkFunc(func(p []byte) error {
		enqueue(p, false)
		return nil
	}))

	payload := make([]byte, 64*1024)
	for i := range payload {
		payload[i] = byte((i*31 + 7) & 0xFF)
	}
	sender.Write(payload)

	var received bytes.Buffer
	for step := 0; step < 5000 && !sender.AllAcked(); step++ {
		nowMs += 10
		if err := sender.Step(nowMs); err != nil {
			t.Fatalf("sender.Step failed: %v", err)
		}

		due := wire
		wire = nil
		var remaining []*scheduledPkt
		for _, sp := range due {
			if sp.deliverAt <= nowMs {
				if sp.toRecv {
					if err := receiver.OnPacket(sp.data); err != nil {
						t.Fatalf("receiver.OnPacket failed: %v", err)
					}
					if chunk := receiver.Read(); len(chunk) > 0 {
						received.Write(chunk)
					}
				} else {
					if err := sender.OnPacket(sp.data, nowMs); err != nil {
						t.Fatalf("sender.OnPacket failed: %v", err)
					}
				}
			} else {
				remaining = append(remaining, sp)
			}
		}
		wire = append(remaining, wire...)
	}

	if !sender.AllAcked() {
		t.Fatalf("transfer did not finish within simulation budget (received %d/%d bytes)", received.Len(), len(payload))
	}
	if !bytes.Equal(received.Bytes(), payload) {
		t.Fatalf("received payload mismatch: got %d bytes, want %d bytes", received.Len(), len(payload))
	}
	if sender.Retransmissions() == 0 {
		t.Fatalf("expected retransmissions under 15%% packet loss")
	}
}
