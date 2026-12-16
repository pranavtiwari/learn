package http2

import (
	"bytes"
	"encoding/binary"
	"errors"
	"net"
	"sync"
	"testing"
)

type errWriteCloser struct {
	bytes.Buffer
	failWrites bool
}

func (e *errWriteCloser) Read(p []byte) (int, error) { return e.Buffer.Read(p) }
func (e *errWriteCloser) Write(p []byte) (int, error) {
	if e.failWrites {
		return 0, errors.New("injected write error")
	}
	return e.Buffer.Write(p)
}
func (e *errWriteCloser) Close() error { return nil }

func TestFrameWireRoundTripAndReservedBitMasking(t *testing.T) {
	var buf bytes.Buffer
	want := Frame{
		Header: FrameHeader{
			Type:     FrameData,
			Flags:    FlagEndStream,
			StreamID: 0x80000007, // reserved R bit set; must be masked on wire
		},
		Payload: []byte("hello-h2"),
	}
	if err := WriteFrame(&buf, want); err != nil {
		t.Fatalf("WriteFrame failed: %v", err)
	}
	raw := buf.Bytes()
	if len(raw) != 9+len(want.Payload) {
		t.Fatalf("expected 9-byte header + payload, got %d bytes", len(raw))
	}
	if raw[0] != 0 || raw[1] != 0 || raw[2] != 8 || raw[3] != FrameData || raw[4] != FlagEndStream {
		t.Fatalf("unexpected header bytes: %x", raw[:9])
	}
	if raw[5]&0x80 != 0 {
		t.Fatalf("expected reserved bit to be cleared on wire, got %02x", raw[5])
	}
	got, err := ReadFrame(&buf)
	if err != nil {
		t.Fatalf("ReadFrame failed: %v", err)
	}
	if got.Header.StreamID != 7 || got.Header.Flags != FlagEndStream || string(got.Payload) != "hello-h2" {
		t.Fatalf("ReadFrame mismatch: %+v", got)
	}

	// ReadFrame must also mask incoming reserved bit on StreamID.
	var rawBuf bytes.Buffer
	var hdr [9]byte
	hdr[3] = FrameSettings
	binary.BigEndian.PutUint32(hdr[5:9], 0x80000009)
	rawBuf.Write(hdr[:])
	got2, err := ReadFrame(&rawBuf)
	if err != nil {
		t.Fatalf("ReadFrame with reserved bit failed: %v", err)
	}
	if got2.Header.StreamID != 9 {
		t.Fatalf("expected StreamID 9 after masking reserved bit, got %d", got2.Header.StreamID)
	}
}

func TestHPACKDynamicTableCompressionEvictionAndAtomicity(t *testing.T) {
	enc := NewHPACKTable(2)
	dec := NewHPACKTable(2)

	h1 := [][2]string{{":method", "GET"}, {"authorization", "Bearer super-secret-token-value"}}
	b1 := enc.Encode(h1)
	d1, err := dec.Decode(b1)
	if err != nil || len(d1) != 2 || d1[1] != h1[1] {
		t.Fatalf("Decode(h1) = %v, %v", d1, err)
	}

	b2 := enc.Encode(h1)
	if len(b2) >= len(b1)/2 {
		t.Fatalf("expected dynamic table compression on repeat headers: first=%dB second=%dB", len(b1), len(b2))
	}
	d2, err := dec.Decode(b2)
	if err != nil || len(d2) != 2 || d2[0] != h1[0] || d2[1] != h1[1] {
		t.Fatalf("Decode(h2) = %v, %v", d2, err)
	}

	// Evict h1[0] and h1[1] by encoding two new entries.
	h3 := [][2]string{{"x-req", "1"}, {"x-trace", "2"}}
	b3 := enc.Encode(h3)
	d3, err := dec.Decode(b3)
	if err != nil || len(d3) != 2 || d3[0] != h3[0] || d3[1] != h3[1] {
		t.Fatalf("Decode(h3) after eviction = %v, %v", d3, err)
	}

	// Re-encoding evicted headers must emit literals (0x00) and decode cleanly.
	b4 := enc.Encode(h1)
	if len(b4) < len(b1) || b4[0] != 0x00 {
		t.Fatalf("expected literal re-encoding after eviction, got %x", b4)
	}
	d4, err := dec.Decode(b4)
	if err != nil || len(d4) != 2 || d4[0] != h1[0] || d4[1] != h1[1] {
		t.Fatalf("Decode(h1) after eviction = %v, %v", d4, err)
	}

	// Decode error mid-stream must not partially mutate dec's table:
	// Valid literal entry followed by invalid indexed entry 99.
	bad := enc.Encode([][2]string{{"x-bad", "val"}})
	bad = append(bad, 0x01, 0x00, 99)
	if _, err := dec.Decode(bad); err == nil {
		t.Fatal("expected Decode error on out-of-range index")
	}
	// Table must still match h1 at indices [1, 0] (not polluted by "x-bad").
	check := [][2]string{{":method", "GET"}, {"authorization", "Bearer super-secret-token-value"}}
	// Manually decode indexed 1 and 0 which correspond to h1[0] and h1[1].
	gotCheck, err := dec.Decode([]byte{0x01, 0x00, 0x01, 0x01, 0x00, 0x00})
	if err != nil || len(gotCheck) != 2 || gotCheck[0] != check[0] || gotCheck[1] != check[1] {
		t.Fatalf("expected atomic Decode rollback on error, got %v, %v", gotCheck, err)
	}
}

func TestMultiplexingPerStreamExhaustionAndWindowInspection(t *testing.T) {
	c1, c2 := net.Pipe()
	defer c1.Close()
	defer c2.Close()

	client := NewConn(c1, 100)
	server := NewConn(c2, 100)
	dec := NewHPACKTable(64)

	if client.ConnWindow() != 100 || client.StreamWindow(99) != 100 {
		t.Fatalf("unexpected initial windows: conn=%d stream99=%d", client.ConnWindow(), client.StreamWindow(99))
	}

	errCh := make(chan error, 1)
	go func() {
		if err := client.SendHeaders(1, [][2]string{{":path", "/a"}}, false); err != nil {
			errCh <- err
			return
		}
		if err := client.SendHeaders(3, [][2]string{{":path", "/b"}}, false); err != nil {
			errCh <- err
			return
		}
		// Stream 1 consumes 80 -> connWin=20, stream1=20, stream3=100.
		if err := client.SendData(1, make([]byte, 80), false); err != nil {
			errCh <- err
			return
		}
		// Stream 3 consumes 20 -> connWin=0, stream1=20, stream3=80.
		if err := client.SendData(3, make([]byte, 20), false); err != nil {
			errCh <- err
			return
		}
		// Read connection WINDOW_UPDATE(0, 100) -> connWin=100, stream1=20, stream3=80.
		if _, err := client.NextFrame(); err != nil {
			errCh <- err
			return
		}
		if client.ConnWindow() != 100 || client.StreamWindow(1) != 20 || client.StreamWindow(3) != 80 {
			errCh <- errors.New("window accounting mismatch after conn WINDOW_UPDATE")
			return
		}
		// connWindow (100) > streamWindow[1] (20): sending 30 on stream 1 must fail!
		if err := client.SendData(1, make([]byte, 30), false); !errors.Is(err, ErrWindowExhausted) {
			errCh <- errors.New("expected ErrWindowExhausted for stream 1 when connWindow > streamWindow")
			return
		}
		// Stream 3 still has 80 available, so sending 30 on stream 3 must succeed.
		if err := client.SendData(3, make([]byte, 30), true); err != nil {
			errCh <- err
			return
		}
		// Receive stream 1 WINDOW_UPDATE(1, 50) -> stream1=70.
		if _, err := client.NextFrame(); err != nil {
			errCh <- err
			return
		}
		if err := client.SendData(1, make([]byte, 30), true); err != nil {
			errCh <- err
			return
		}
		if err := client.SendGoAway(3, 0); err != nil {
			errCh <- err
			return
		}
		errCh <- nil
	}()

	streamBytes := map[uint32]int{}
	for i := 0; i < 4; i++ {
		f, err := server.NextFrame()
		if err != nil {
			t.Fatalf("server NextFrame %d failed: %v", i, err)
		}
		if f.Header.Type == FrameHeaders {
			if _, err := dec.Decode(f.Payload); err != nil {
				t.Fatalf("server HPACK Decode failed: %v", err)
			}
		} else if f.Header.Type == FrameData {
			streamBytes[f.Header.StreamID] += len(f.Payload)
		}
	}

	if err := server.SendWindowUpdate(0, 100); err != nil {
		t.Fatal(err)
	}
	fData3, err := server.NextFrame()
	if err != nil || fData3.Header.Type != FrameData || fData3.Header.StreamID != 3 {
		t.Fatalf("expected stream 3 DATA frame, got %+v (%v)", fData3, err)
	}
	streamBytes[3] += len(fData3.Payload)

	if err := server.SendWindowUpdate(1, 50); err != nil {
		t.Fatal(err)
	}
	fData1, err := server.NextFrame()
	if err != nil || fData1.Header.Type != FrameData || fData1.Header.StreamID != 1 {
		t.Fatalf("expected final stream 1 DATA frame, got %+v (%v)", fData1, err)
	}
	streamBytes[1] += len(fData1.Payload)

	fGoAway, err := server.NextFrame()
	if err != nil || fGoAway.Header.Type != FrameGoAway {
		t.Fatalf("expected GOAWAY, got %+v (%v)", fGoAway, err)
	}
	if lastID := binary.BigEndian.Uint32(fGoAway.Payload[0:4]); lastID != 3 {
		t.Fatalf("GOAWAY lastStreamID = %d, want 3", lastID)
	}

	if err := <-errCh; err != nil {
		t.Fatalf("client goroutine error: %v", err)
	}
	if streamBytes[1] != 110 || streamBytes[3] != 50 {
		t.Fatalf("unexpected stream byte totals: %+v", streamBytes)
	}
}

func TestValidationWindowErrorsAndWriteRollback(t *testing.T) {
	rw := &errWriteCloser{}
	c := NewConn(rw, 100)

	if err := c.SendHeaders(0, [][2]string{{":path", "/"}}, false); err == nil {
		t.Fatal("expected error for SendHeaders with streamID 0")
	}
	if err := c.SendData(0, []byte("abc"), false); err == nil {
		t.Fatal("expected error for SendData with streamID 0")
	}
	if err := c.SendWindowUpdate(0, 0); err == nil {
		t.Fatal("expected error for SendWindowUpdate increment 0")
	}
	if err := c.SendWindowUpdate(0, 0x80000000); err == nil {
		t.Fatal("expected error for SendWindowUpdate increment > 0x7FFFFFFF")
	}

	// Rollback windows when WriteFrame fails.
	rw.failWrites = true
	if err := c.SendData(1, make([]byte, 40), false); err == nil {
		t.Fatal("expected injected write error")
	}
	if c.ConnWindow() != 100 || c.StreamWindow(1) != 100 {
		t.Fatalf("expected windows rolled back to 100 on WriteFrame failure, got conn=%d stream=%d",
			c.ConnWindow(), c.StreamWindow(1))
	}

	// NextFrame WINDOW_UPDATE validation: len != 4, inc == 0, overflow > 0x7FFFFFFF.
	rw.failWrites = false
	for _, tc := range []struct {
		name  string
		frame Frame
	}{
		{"bad_len", Frame{Header: FrameHeader{Type: FrameWindowUpdate, StreamID: 0}, Payload: []byte{1, 2}}},
		{"zero_inc", Frame{Header: FrameHeader{Type: FrameWindowUpdate, StreamID: 0}, Payload: []byte{0, 0, 0, 0}}},
		{"conn_overflow", Frame{Header: FrameHeader{Type: FrameWindowUpdate, StreamID: 0}, Payload: []byte{0x7F, 0xFF, 0xFF, 0xFF}}},
		{"stream_overflow", Frame{Header: FrameHeader{Type: FrameWindowUpdate, StreamID: 1}, Payload: []byte{0x7F, 0xFF, 0xFF, 0xFF}}},
	} {
		var buf bytes.Buffer
		_ = WriteFrame(&buf, tc.frame)
		conn := NewConn(&errWriteCloser{Buffer: buf}, 100)
		if _, err := conn.NextFrame(); err == nil {
			t.Fatalf("expected NextFrame error for %s", tc.name)
		}
	}
}

func TestConcurrentNextFrameAndSendDataUnderRace(t *testing.T) {
	c1, c2 := net.Pipe()
	defer c1.Close()
	defer c2.Close()

	client := NewConn(c1, 1024)
	server := NewConn(c2, 1024)

	var wg sync.WaitGroup
	wg.Add(2)

	// Reader goroutine on client waits on NextFrame while writer goroutine calls SendData.
	go func() {
		defer wg.Done()
		for i := 0; i < 10; i++ {
			if _, err := client.NextFrame(); err != nil {
				return
			}
		}
	}()

	go func() {
		defer wg.Done()
		for i := 0; i < 10; i++ {
			if err := client.SendData(1, []byte("ping"), false); err != nil {
				t.Errorf("client SendData %d failed: %v", i, err)
				return
			}
		}
	}()

	for i := 0; i < 10; i++ {
		if _, err := server.NextFrame(); err != nil {
			t.Fatalf("server NextFrame %d failed: %v", i, err)
		}
		if err := server.SendWindowUpdate(1, 4); err != nil {
			t.Fatalf("server SendWindowUpdate %d failed: %v", i, err)
		}
	}
	wg.Wait()
}
