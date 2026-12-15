package dnswire

import (
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"net"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func wireU16(buf *bytes.Buffer, v uint16) {
	var b [2]byte
	binary.BigEndian.PutUint16(b[:], v)
	buf.Write(b[:])
}

func wireU32(buf *bytes.Buffer, v uint32) {
	var b [4]byte
	binary.BigEndian.PutUint32(b[:], v)
	buf.Write(b[:])
}

func TestHeaderFlagBits(t *testing.T) {
	h := Header{Flags: 0x8383} // QR | TC | RD | RCODE=3
	if !h.QR() {
		t.Fatal("QR() = false, want true")
	}
	if h.Opcode() != 0 {
		t.Fatalf("Opcode() = %d, want 0", h.Opcode())
	}
	if !h.TC() {
		t.Fatal("TC() = false, want true")
	}
	if !h.RD() {
		t.Fatal("RD() = false, want true")
	}
	if h.RCODE() != 3 {
		t.Fatalf("RCODE() = %d, want 3", h.RCODE())
	}
	h2 := Header{Flags: 0x2800}
	if h2.Opcode() != 5 {
		t.Fatalf("Opcode() = %d, want 5", h2.Opcode())
	}
	if h2.QR() || h2.TC() || h2.RD() || h2.RCODE() != 0 {
		t.Fatalf("h2 flags misdecoded: %+v", h2)
	}
}

func TestBuildQueryParsesBack(t *testing.T) {
	wire, err := BuildQuery(42, "www.example.com", TypeA)
	if err != nil {
		t.Fatalf("BuildQuery: %v", err)
	}
	msg, err := ParseMessage(wire)
	if err != nil {
		t.Fatalf("ParseMessage(BuildQuery): %v", err)
	}
	if msg.Header.ID != 42 {
		t.Fatalf("ID = %d, want 42", msg.Header.ID)
	}
	if msg.Header.QR() {
		t.Fatal("query must have QR clear")
	}
	if !msg.Header.RD() {
		t.Fatal("query must have RD set")
	}
	if msg.Header.QDCount != 1 || len(msg.Questions) != 1 {
		t.Fatalf("QDCount=%d questions=%d, want 1/1", msg.Header.QDCount, len(msg.Questions))
	}
	q := msg.Questions[0]
	if q.Name != "www.example.com" || q.Type != TypeA || q.Class != ClassIN {
		t.Fatalf("question = %+v", q)
	}
	if len(msg.Answers) != 0 {
		t.Fatalf("query answers = %v, want none", msg.Answers)
	}
}

func TestRoundTripMessages(t *testing.T) {
	longTXT := strings.Repeat("x", 300)
	cases := []struct {
		name string
		msg  *Message
	}{
		{
			name: "A",
			msg: &Message{
				Header:    Header{ID: 0xBEEF, Flags: 0x8180},
				Questions: []Question{{Name: "example.com", Type: TypeA, Class: ClassIN}},
				Answers: []Record{
					{Name: "example.com", Type: TypeA, Class: ClassIN, TTL: 300, Data: "93.184.216.34"},
					{Name: "example.com", Type: TypeA, Class: ClassIN, TTL: 60, Data: "93.184.216.35"},
				},
			},
		},
		{
			name: "CNAME",
			msg: &Message{
				Header:    Header{ID: 7, Flags: 0x8180},
				Questions: []Question{{Name: "www.example.com", Type: TypeCNAME, Class: ClassIN}},
				Answers: []Record{
					{Name: "www.example.com", Type: TypeCNAME, Class: ClassIN, TTL: 120, Data: "example.com"},
				},
			},
		},
		{
			name: "AAAA",
			msg: &Message{
				Header:    Header{ID: 8, Flags: 0x8180},
				Questions: []Question{{Name: "example.com", Type: TypeAAAA, Class: ClassIN}},
				Answers: []Record{
					{Name: "example.com", Type: TypeAAAA, Class: ClassIN, TTL: 300, Data: "2001:db8::1"},
				},
			},
		},
		{
			name: "TXT short and long",
			msg: &Message{
				Header:    Header{ID: 9, Flags: 0x8180},
				Questions: []Question{{Name: "example.com", Type: TypeTXT, Class: ClassIN}},
				Answers: []Record{
					{Name: "example.com", Type: TypeTXT, Class: ClassIN, TTL: 300, Data: "hello world"},
					{Name: "example.com", Type: TypeTXT, Class: ClassIN, TTL: 300, Data: longTXT},
				},
			},
		},
		{
			name: "unknown type hex",
			msg: &Message{
				Header:    Header{ID: 10, Flags: 0x8180},
				Questions: []Question{{Name: "example.com", Type: 99, Class: ClassIN}},
				Answers: []Record{
					{Name: "example.com", Type: 99, Class: ClassIN, TTL: 300, Data: "deadbeef"},
				},
			},
		},
		{
			name: "root name",
			msg: &Message{
				Header:    Header{ID: 11, Flags: 0x8180},
				Questions: []Question{{Name: ".", Type: TypeTXT, Class: ClassIN}},
				Answers: []Record{
					{Name: ".", Type: TypeTXT, Class: ClassIN, TTL: 300, Data: "root"},
				},
			},
		},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			wire, err := EncodeMessage(tc.msg)
			if err != nil {
				t.Fatalf("EncodeMessage: %v", err)
			}
			got, err := ParseMessage(wire)
			if err != nil {
				t.Fatalf("ParseMessage: %v", err)
			}
			if got.Header.ID != tc.msg.Header.ID || got.Header.Flags != tc.msg.Header.Flags {
				t.Fatalf("header = %+v, want ID=%d Flags=%#x", got.Header, tc.msg.Header.ID, tc.msg.Header.Flags)
			}
			if got.Header.QDCount != uint16(len(tc.msg.Questions)) ||
				got.Header.ANCount != uint16(len(tc.msg.Answers)) {
				t.Fatalf("counts QD=%d AN=%d", got.Header.QDCount, got.Header.ANCount)
			}
			if len(got.Questions) != len(tc.msg.Questions) {
				t.Fatalf("questions %d, want %d", len(got.Questions), len(tc.msg.Questions))
			}
			for i := range tc.msg.Questions {
				if got.Questions[i] != tc.msg.Questions[i] {
					t.Fatalf("question %d = %+v, want %+v", i, got.Questions[i], tc.msg.Questions[i])
				}
			}
			if len(got.Answers) != len(tc.msg.Answers) {
				t.Fatalf("answers %d, want %d", len(got.Answers), len(tc.msg.Answers))
			}
			for i := range tc.msg.Answers {
				if got.Answers[i] != tc.msg.Answers[i] {
					t.Fatalf("answer %d = %+v, want %+v", i, got.Answers[i], tc.msg.Answers[i])
				}
			}
		})
	}
}

func TestEncodeRejectsBadNamesAndData(t *testing.T) {
	badNames := []string{
		strings.Repeat("a", 64) + ".com",  // label over 63
		"www..example.com",                // empty label
		strings.Repeat("a.", 200) + "com", // wire length over 255
	}
	for _, name := range badNames {
		msg := &Message{
			Header:    Header{ID: 1, Flags: 0x0100},
			Questions: []Question{{Name: name, Type: TypeA, Class: ClassIN}},
		}
		if _, err := EncodeMessage(msg); !errors.Is(err, ErrBadName) {
			t.Fatalf("EncodeMessage(%q): expected ErrBadName, got %v", name, err)
		}
	}
	msg := &Message{
		Header:    Header{ID: 1, Flags: 0x8180},
		Questions: []Question{{Name: "example.com", Type: TypeA, Class: ClassIN}},
		Answers:   []Record{{Name: "example.com", Type: TypeA, Class: ClassIN, TTL: 60, Data: "not-an-ip"}},
	}
	if _, err := EncodeMessage(msg); err == nil {
		t.Fatal("EncodeMessage with invalid A data: expected error, got nil")
	}
}

// hand-built response: question at offset 12 is www.example.com;
// the "example" label starts at offset 16 (0x10).
func TestParseCompressedPacket(t *testing.T) {
	var buf bytes.Buffer
	wireU16(&buf, 0x1234)
	wireU16(&buf, 0x8180)
	wireU16(&buf, 1) // QD
	wireU16(&buf, 2) // AN
	wireU16(&buf, 0)
	wireU16(&buf, 0)
	// Question name at offset 12.
	buf.WriteByte(3)
	buf.WriteString("www")
	buf.WriteByte(7)
	buf.WriteString("example")
	buf.WriteByte(3)
	buf.WriteString("com")
	buf.WriteByte(0)
	wireU16(&buf, TypeA)
	wireU16(&buf, ClassIN)
	// Answer 1: name = pointer to offset 12, A record.
	buf.Write([]byte{0xC0, 0x0C})
	wireU16(&buf, TypeA)
	wireU16(&buf, ClassIN)
	wireU32(&buf, 300)
	wireU16(&buf, 4)
	buf.Write([]byte{93, 184, 216, 34})
	// Answer 2: name = pointer to offset 12, CNAME whose RDATA is a
	// pointer to offset 16 ("example.com") — pointer inside RDATA.
	buf.Write([]byte{0xC0, 0x0C})
	wireU16(&buf, TypeCNAME)
	wireU16(&buf, ClassIN)
	wireU32(&buf, 60)
	wireU16(&buf, 2)
	buf.Write([]byte{0xC0, 0x10})

	msg, err := ParseMessage(buf.Bytes())
	if err != nil {
		t.Fatalf("ParseMessage(compressed): %v", err)
	}
	if len(msg.Answers) != 2 {
		t.Fatalf("answers = %d, want 2", len(msg.Answers))
	}
	a := msg.Answers[0]
	if a.Name != "www.example.com" || a.Type != TypeA || a.TTL != 300 || a.Data != "93.184.216.34" {
		t.Fatalf("answer0 = %+v", a)
	}
	c := msg.Answers[1]
	if c.Name != "www.example.com" || c.Type != TypeCNAME || c.TTL != 60 || c.Data != "example.com" {
		t.Fatalf("answer1 = %+v", c)
	}
}

func TestParsePointerLoop(t *testing.T) {
	var buf bytes.Buffer
	wireU16(&buf, 1)
	wireU16(&buf, 0x8180)
	wireU16(&buf, 1)
	wireU16(&buf, 0)
	wireU16(&buf, 0)
	wireU16(&buf, 0)
	// Question name at offset 12 points at itself.
	buf.Write([]byte{0xC0, 0x0C})
	wireU16(&buf, TypeA)
	wireU16(&buf, ClassIN)
	_, err := ParseMessage(buf.Bytes())
	if !errors.Is(err, ErrBadPointer) {
		t.Fatalf("expected ErrBadPointer, got %v", err)
	}
}

func TestParseBadPointerBeyondPacket(t *testing.T) {
	var buf bytes.Buffer
	wireU16(&buf, 1)
	wireU16(&buf, 0x8180)
	wireU16(&buf, 1)
	wireU16(&buf, 1)
	wireU16(&buf, 0)
	wireU16(&buf, 0)
	buf.WriteByte(3)
	buf.WriteString("www")
	buf.WriteByte(0)
	wireU16(&buf, TypeA)
	wireU16(&buf, ClassIN)
	// Answer name points far beyond the packet.
	buf.Write([]byte{0xC0, 0xFF})
	wireU16(&buf, TypeA)
	wireU16(&buf, ClassIN)
	wireU32(&buf, 60)
	wireU16(&buf, 4)
	buf.Write([]byte{1, 2, 3, 4})
	_, err := ParseMessage(buf.Bytes())
	if !errors.Is(err, ErrBadPointer) {
		t.Fatalf("expected ErrBadPointer, got %v", err)
	}
}

func TestParseBadLabelLength(t *testing.T) {
	var buf bytes.Buffer
	wireU16(&buf, 1)
	wireU16(&buf, 0x8180)
	wireU16(&buf, 1)
	wireU16(&buf, 0)
	wireU16(&buf, 0)
	wireU16(&buf, 0)
	buf.WriteByte(0x40) // 64: not a pointer (top bits 01), over 63
	buf.WriteString("aaaa")
	_, err := ParseMessage(buf.Bytes())
	if !errors.Is(err, ErrBadName) {
		t.Fatalf("expected ErrBadName, got %v", err)
	}
}

func TestParseTruncated(t *testing.T) {
	// Short header.
	if _, err := ParseMessage([]byte{0x00, 0x01, 0x02}); !errors.Is(err, ErrTruncated) {
		t.Fatalf("short header: expected ErrTruncated, got %v", err)
	}
	// Name label promises 5 bytes, only 2 present.
	var buf bytes.Buffer
	wireU16(&buf, 1)
	wireU16(&buf, 0x8180)
	wireU16(&buf, 1)
	wireU16(&buf, 0)
	wireU16(&buf, 0)
	wireU16(&buf, 0)
	buf.WriteByte(5)
	buf.WriteString("ab")
	if _, err := ParseMessage(buf.Bytes()); !errors.Is(err, ErrTruncated) {
		t.Fatalf("truncated name: expected ErrTruncated, got %v", err)
	}
	// RDATA beyond packet: valid message minus its last byte.
	wire, err := EncodeMessage(&Message{
		Header:    Header{ID: 3, Flags: 0x8180},
		Questions: []Question{{Name: "example.com", Type: TypeA, Class: ClassIN}},
		Answers:   []Record{{Name: "example.com", Type: TypeA, Class: ClassIN, TTL: 300, Data: "192.0.2.1"}},
	})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := ParseMessage(wire[:len(wire)-1]); !errors.Is(err, ErrTruncated) {
		t.Fatalf("truncated rdata: expected ErrTruncated, got %v", err)
	}
	// Empty input.
	if _, err := ParseMessage(nil); !errors.Is(err, ErrTruncated) {
		t.Fatalf("empty: expected ErrTruncated, got %v", err)
	}
}

func TestCacheExpiryMinTTLAndCase(t *testing.T) {
	c := NewCache()
	now := time.Unix(1700000000, 0)
	records := []Record{
		{Name: "www.example.com", Type: TypeA, Class: ClassIN, TTL: 300, Data: "192.0.2.1"},
		{Name: "www.example.com", Type: TypeA, Class: ClassIN, TTL: 60, Data: "192.0.2.2"},
	}
	c.Set("WWW.Example.COM", TypeA, records, now)
	if c.Len() != 1 {
		t.Fatalf("Len() = %d, want 1", c.Len())
	}
	// Case-insensitive hit just before min-TTL expiry.
	got, ok := c.Get("www.example.com", TypeA, now.Add(59*time.Second))
	if !ok || len(got) != 2 || got[0].Data != "192.0.2.1" {
		t.Fatalf("Get(+59s) = %v, %v", got, ok)
	}
	// Different qtype misses.
	if _, ok := c.Get("www.example.com", TypeAAAA, now); ok {
		t.Fatal("Get wrong qtype hit, want miss")
	}
	// At min-TTL expiry the entry is gone (and evicted).
	if _, ok := c.Get("www.example.com", TypeA, now.Add(60*time.Second)); ok {
		t.Fatal("Get(+60s) hit, want miss (min TTL wins)")
	}
	if c.Len() != 0 {
		t.Fatalf("Len() after expiry = %d, want 0 (evicted)", c.Len())
	}
	// Zero min-TTL and empty sets store nothing.
	c.Set("zero.example.com", TypeA, []Record{
		{Name: "zero.example.com", Type: TypeA, Class: ClassIN, TTL: 0, Data: "192.0.2.9"},
	}, now)
	if _, ok := c.Get("zero.example.com", TypeA, now); ok {
		t.Fatal("zero-TTL record was cached, want miss")
	}
	c.Set("empty.example.com", TypeA, nil, now)
	if _, ok := c.Get("empty.example.com", TypeA, now); ok {
		t.Fatal("empty record set was cached, want miss")
	}
	if c.Len() != 0 {
		t.Fatalf("Len() = %d, want 0", c.Len())
	}
}

func TestResolverUDPCacheHit(t *testing.T) {
	conn, err := net.ListenPacket("udp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	var count atomic.Int32
	go func() {
		buf := make([]byte, 65535)
		for {
			n, addr, err := conn.ReadFrom(buf)
			if err != nil {
				return
			}
			count.Add(1)
			q, err := ParseMessage(buf[:n])
			if err != nil || len(q.Questions) != 1 {
				continue
			}
			answers := []Record{{
				Name: q.Questions[0].Name, Type: TypeA, Class: ClassIN, TTL: 300, Data: "192.0.2.1",
			}}
			resp := &Message{
				Header:    Header{ID: q.Header.ID, Flags: 0x8180},
				Questions: q.Questions,
				Answers:   answers,
			}
			wire, err := EncodeMessage(resp)
			if err != nil {
				continue
			}
			_, _ = conn.WriteTo(wire, addr)
		}
	}()

	r := &Resolver{Addr: conn.LocalAddr().String(), Cache: NewCache(), Timeout: 2 * time.Second}
	got, err := r.Lookup("example.com", TypeA)
	if err != nil {
		t.Fatalf("Lookup: %v", err)
	}
	if len(got) != 1 || got[0].Data != "192.0.2.1" || got[0].Name != "example.com" {
		t.Fatalf("Lookup = %+v", got)
	}
	got2, err := r.Lookup("EXAMPLE.com", TypeA)
	if err != nil {
		t.Fatalf("second Lookup: %v", err)
	}
	if len(got2) != 1 || got2[0].Data != "192.0.2.1" {
		t.Fatalf("second Lookup = %+v", got2)
	}
	if n := count.Load(); n != 1 {
		t.Fatalf("server saw %d queries, want 1 (second from cache)", n)
	}
}

func TestResolverRCODEError(t *testing.T) {
	conn, err := net.ListenPacket("udp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	go func() {
		buf := make([]byte, 65535)
		n, addr, err := conn.ReadFrom(buf)
		if err != nil {
			return
		}
		q, err := ParseMessage(buf[:n])
		if err != nil {
			return
		}
		resp := &Message{
			Header:    Header{ID: q.Header.ID, Flags: 0x8183}, // QR|RD|RA|RCODE=3
			Questions: q.Questions,
		}
		wire, err := EncodeMessage(resp)
		if err != nil {
			return
		}
		_, _ = conn.WriteTo(wire, addr)
	}()
	r := &Resolver{Addr: conn.LocalAddr().String(), Timeout: 2 * time.Second}
	if _, err := r.Lookup("missing.example.com", TypeA); err == nil {
		t.Fatal("Lookup with RCODE 3: expected error, got nil")
	}
}

func TestResolverTCFallbackToTCP(t *testing.T) {
	udpConn, err := net.ListenPacket("udp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer udpConn.Close()
	port := udpConn.LocalAddr().(*net.UDPAddr).Port

	tcpLn, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", port))
	if err != nil {
		t.Fatal(err)
	}
	defer tcpLn.Close()

	var udpCount, tcpCount atomic.Int32
	go func() {
		buf := make([]byte, 65535)
		for {
			n, addr, err := udpConn.ReadFrom(buf)
			if err != nil {
				return
			}
			udpCount.Add(1)
			q, err := ParseMessage(buf[:n])
			if err != nil {
				continue
			}
			// Truncated stub: QR|TC|RD, no answers.
			resp := &Message{
				Header:    Header{ID: q.Header.ID, Flags: 0x8300},
				Questions: q.Questions,
			}
			wire, err := EncodeMessage(resp)
			if err != nil {
				continue
			}
			_, _ = udpConn.WriteTo(wire, addr)
		}
	}()
	go func() {
		for {
			conn, err := tcpLn.Accept()
			if err != nil {
				return
			}
			go func(conn net.Conn) {
				defer conn.Close()
				var lenBuf [2]byte
				if _, err := io.ReadFull(conn, lenBuf[:]); err != nil {
					return
				}
				n := int(binary.BigEndian.Uint16(lenBuf[:]))
				query := make([]byte, n)
				if _, err := io.ReadFull(conn, query); err != nil {
					return
				}
				tcpCount.Add(1)
				q, err := ParseMessage(query)
				if err != nil || len(q.Questions) != 1 {
					return
				}
				resp := &Message{
					Header:    Header{ID: q.Header.ID, Flags: 0x8180},
					Questions: q.Questions,
					Answers: []Record{{
						Name: q.Questions[0].Name, Type: TypeA, Class: ClassIN, TTL: 300, Data: "198.51.100.7",
					}},
				}
				wire, err := EncodeMessage(resp)
				if err != nil {
					return
				}
				var outLen [2]byte
				binary.BigEndian.PutUint16(outLen[:], uint16(len(wire)))
				_, _ = conn.Write(append(outLen[:], wire...))
			}(conn)
		}
	}()

	r := &Resolver{Addr: fmt.Sprintf("127.0.0.1:%d", port), Timeout: 2 * time.Second}
	got, err := r.Lookup("example.com", TypeA)
	if err != nil {
		t.Fatalf("Lookup with TC fallback: %v", err)
	}
	if len(got) != 1 || got[0].Data != "198.51.100.7" {
		t.Fatalf("Lookup = %+v, want A 198.51.100.7", got)
	}
	if n := udpCount.Load(); n != 1 {
		t.Fatalf("udp queries = %d, want 1", n)
	}
	if n := tcpCount.Load(); n != 1 {
		t.Fatalf("tcp queries = %d, want 1", n)
	}
}

func BenchmarkParseMessage(b *testing.B) {
	msg := &Message{
		Header:    Header{ID: 42, Flags: 0x8180},
		Questions: []Question{{Name: "www.example.com", Type: TypeA, Class: ClassIN}},
		Answers: []Record{
			{Name: "www.example.com", Type: TypeA, Class: ClassIN, TTL: 300, Data: "93.184.216.34"},
			{Name: "www.example.com", Type: TypeTXT, Class: ClassIN, TTL: 300, Data: "hello dns world"},
		},
	}
	wire, err := EncodeMessage(msg)
	if err != nil {
		b.Fatal(err)
	}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		got, err := ParseMessage(wire)
		if err != nil {
			b.Fatal(err)
		}
		_ = got
	}
}

func BenchmarkEncodeMessage(b *testing.B) {
	msg := &Message{
		Header:    Header{ID: 42, Flags: 0x8180},
		Questions: []Question{{Name: "www.example.com", Type: TypeA, Class: ClassIN}},
		Answers: []Record{
			{Name: "www.example.com", Type: TypeA, Class: ClassIN, TTL: 300, Data: "93.184.216.34"},
			{Name: "www.example.com", Type: TypeTXT, Class: ClassIN, TTL: 300, Data: "hello dns world"},
		},
	}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		wire, err := EncodeMessage(msg)
		if err != nil {
			b.Fatal(err)
		}
		_ = wire
	}
}
