package realtime

import (
	"bytes"
	"errors"
	"fmt"
	"io"
	"math/rand"
	"net"
	"strings"
	"testing"
	"time"
)

func TestHandshakeVectorAndValidation(t *testing.T) {
	if got := ComputeAcceptKey("dGhlIHNhbXBsZSBub25jZQ=="); got != "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=" {
		t.Fatalf("ComputeAcceptKey RFC vector: got %q", got)
	}
	resp := string(BuildHandshakeResponse("dGhlIHNhbXBsZSBub25jZQ=="))
	if !strings.HasPrefix(resp, "HTTP/1.1 101") || !strings.Contains(resp, "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=") {
		t.Fatalf("bad 101 response: %q", resp)
	}
	good := map[string]string{"upgrade": "WebSocket", "connection": "keep-alive, Upgrade", "sec-websocket-key": "dGhlIHNhbXBsZSBub25jZQ==", "sec-websocket-version": "13"}
	if err := ValidateHandshake(good); err != nil {
		t.Fatalf("valid handshake rejected: %v", err)
	}
	for name, mut := range map[string]func(map[string]string){
		"no upgrade":   func(h map[string]string) { h["upgrade"] = "h2c" },
		"no conn upg":  func(h map[string]string) { h["connection"] = "keep-alive" },
		"short key":    func(h map[string]string) { h["sec-websocket-key"] = "AA==" },
		"bad b64 key":  func(h map[string]string) { h["sec-websocket-key"] = "!!!" },
		"bad version":  func(h map[string]string) { h["sec-websocket-version"] = "12" },
		"missing key":  func(h map[string]string) { delete(h, "sec-websocket-key") },
	} {
		h := map[string]string{}
		for k, v := range good {
			h[k] = v
		}
		mut(h)
		if err := ValidateHandshake(h); err == nil {
			t.Fatalf("%s: expected error", name)
		}
	}
	if !HeaderContainsToken("keep-alive, Upgrade", "upgrade") || HeaderContainsToken("keep-alive", "upgrade") {
		t.Fatal("HeaderContainsToken wrong")
	}
}

func TestFrameRoundTripLengthsAndMasking(t *testing.T) {
	key := [4]byte{0x11, 0x22, 0x33, 0x44}
	for _, n := range []int{0, 1, 125, 126, 200, 65535, 65536, 70000} {
		payload := make([]byte, n)
		for i := range payload {
			payload[i] = byte(i % 251)
		}
		var buf bytes.Buffer
		if err := WriteFrame(&buf, true, OpBinary, payload, true, key); err != nil {
			t.Fatalf("n=%d WriteFrame: %v", n, err)
		}
		got, err := ReadFrame(&buf, true)
		if err != nil || !got.FIN || got.Opcode != OpBinary || !got.Masked || !bytes.Equal(got.Payload, payload) {
			t.Fatalf("n=%d roundtrip mismatch err=%v len=%d", n, err, len(got.Payload))
		}
		if buf.Len() != 0 {
			t.Fatalf("n=%d leftover %d bytes", n, buf.Len())
		}
		// unmasked server-style on raw bytes check: second byte mask bit
		var buf2 bytes.Buffer
		if err := WriteFrame(&buf2, true, OpText, []byte("hi"), false, key); err != nil {
			t.Fatal(err)
		}
		fr, err := ReadFrame(&buf2, false)
		if err != nil || string(fr.Payload) != "hi" {
			t.Fatalf("unmasked roundtrip: %v %q", err, fr.Payload)
		}
	}
}

func TestFrameAdversarial(t *testing.T) {
	key := [4]byte{1, 2, 3, 4}
	// Unmasked client frame to server must fail.
	var buf bytes.Buffer
	_ = WriteFrame(&buf, true, OpText, []byte("x"), false, key)
	if _, err := ReadFrame(&buf, true); !errors.Is(err, ErrProtocol) {
		t.Fatalf("unmasked->server: %v", err)
	}
	// Masked server frame to client must fail.
	buf.Reset()
	_ = WriteFrame(&buf, true, OpText, []byte("x"), true, key)
	if _, err := ReadFrame(&buf, false); !errors.Is(err, ErrProtocol) {
		t.Fatalf("masked->client: %v", err)
	}
	// Oversized write + crafted oversized header.
	if err := WriteFrame(&bytes.Buffer{}, true, OpBinary, make([]byte, MaxFramePayload+1), false, key); !errors.Is(err, ErrFrameTooLarge) {
		t.Fatalf("oversized write: %v", err)
	}
	var raw bytes.Buffer
	raw.Write([]byte{0x82, 127, 0, 0, 0, 0, 0, 0x20, 0, 0}) // 64-bit len 2MiB
	if _, err := ReadFrame(&raw, false); !errors.Is(err, ErrFrameTooLarge) {
		t.Fatalf("oversized read: %v", err)
	}
	// 64-bit length MSB set.
	raw.Reset()
	raw.Write([]byte{0x82, 127, 0x80, 0, 0, 0, 0, 0, 0, 0})
	if _, err := ReadFrame(&raw, false); !errors.Is(err, ErrProtocol) {
		t.Fatalf("msb length: %v", err)
	}
	// Fragmented ping, reserved opcode, RSV bits, oversized control.
	if err := WriteFrame(&bytes.Buffer{}, false, OpPing, []byte("x"), false, key); !errors.Is(err, ErrProtocol) {
		t.Fatalf("fragmented ping write: %v", err)
	}
	if err := WriteFrame(&bytes.Buffer{}, true, OpPing, make([]byte, 126), false, key); !errors.Is(err, ErrProtocol) {
		t.Fatalf("oversized ping write: %v", err)
	}
	if err := WriteFrame(&bytes.Buffer{}, true, 0x3, []byte("x"), false, key); !errors.Is(err, ErrProtocol) {
		t.Fatalf("reserved opcode: %v", err)
	}
	raw.Reset()
	raw.Write([]byte{0xC1, 0x00}) // RSV1 set
	if _, err := ReadFrame(&raw, false); !errors.Is(err, ErrProtocol) {
		t.Fatalf("rsv: %v", err)
	}
	// Truncated payload.
	raw.Reset()
	raw.Write([]byte{0x81, 0x05, 'h', 'i'})
	if _, err := ReadFrame(&raw, false); err == nil {
		t.Fatal("truncated payload must error")
	}
	// Empty reader -> EOF family.
	if _, err := ReadFrame(bytes.NewReader(nil), false); !errors.Is(err, io.EOF) && !errors.Is(err, io.ErrUnexpectedEOF) {
		t.Fatalf("empty: %v", err)
	}
}

func TestAssembleMessageFragmentation(t *testing.T) {
	op, data, err := AssembleMessage([]Frame{
		{FIN: false, Opcode: OpText, Payload: []byte("Hel")},
		{FIN: true, Opcode: OpPing, Payload: []byte("p")},
		{FIN: false, Opcode: OpContinuation, Payload: []byte("lo ")},
		{FIN: true, Opcode: OpContinuation, Payload: []byte("world")},
	})
	if err != nil || op != OpText || string(data) != "Hello world" {
		t.Fatalf("assemble: %d %q %v", op, data, err)
	}
	if _, _, err := AssembleMessage([]Frame{{FIN: true, Opcode: OpContinuation, Payload: []byte("x")}}); !errors.Is(err, ErrProtocol) {
		t.Fatalf("orphan continuation: %v", err)
	}
	if _, _, err := AssembleMessage([]Frame{{FIN: false, Opcode: OpText, Payload: []byte("x")}}); !errors.Is(err, ErrIncompleteFragment) {
		t.Fatalf("incomplete: %v", err)
	}
	if _, _, err := AssembleMessage([]Frame{
		{FIN: false, Opcode: OpText, Payload: []byte("a")},
		{FIN: true, Opcode: OpBinary, Payload: []byte("b")},
	}); !errors.Is(err, ErrProtocol) {
		t.Fatalf("new data mid-fragment: %v", err)
	}
}

func wsPair(t *testing.T) (*WSConn, *WSConn) {
	t.Helper()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	type res struct {
		c   *WSConn
		err error
	}
	ch := make(chan res, 1)
	go func() {
		conn, err := ln.Accept()
		if err != nil {
			ch <- res{nil, err}
			return
		}
		conn.SetDeadline(time.Now().Add(5 * time.Second))
		ws, err := ServeWebSocket(conn)
		ch <- res{ws, err}
	}()
	raw, err := net.DialTimeout("tcp", ln.Addr().String(), 3*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	raw.SetDeadline(time.Now().Add(5 * time.Second))
	client, err := DialWebSocket(raw, "dGhlIHNhbXBsZSBub25jZQ==", [4]byte{9, 9, 9, 9})
	if err != nil {
		t.Fatalf("client handshake: %v", err)
	}
	sr := <-ch
	if sr.err != nil {
		t.Fatalf("server handshake: %v", sr.err)
	}
	return client, sr.c
}

func TestWebSocketOverTCP(t *testing.T) {
	client, server := wsPair(t)
	defer client.Close()
	defer server.Close()
	// client -> server (masked)
	if err := client.WriteMessage(OpText, []byte("hello server")); err != nil {
		t.Fatal(err)
	}
	op, data, err := server.ReadMessage()
	if err != nil || op != OpText || string(data) != "hello server" {
		t.Fatalf("server read: %d %q %v", op, data, err)
	}
	// server -> client (unmasked)
	if err := server.WriteMessage(OpBinary, []byte{0, 1, 2, 255}); err != nil {
		t.Fatal(err)
	}
	op, data, err = client.ReadMessage()
	if err != nil || op != OpBinary || !bytes.Equal(data, []byte{0, 1, 2, 255}) {
		t.Fatalf("client read: %d %v %v", op, data, err)
	}
	// fragmented client message + interleaved ping handled by ReadMessage:
	// send raw frames via WriteFrame on underlying conn is not exposed, so use
	// ping auto-pong: client ping, server ReadMessage should skip ping and
	// return following text. Pong goes back to client buffer.
	if err := client.WritePing([]byte("hb")); err != nil {
		t.Fatal(err)
	}
	if err := client.WriteMessage(OpText, []byte("after-ping")); err != nil {
		t.Fatal(err)
	}
	op, data, err = server.ReadMessage()
	if err != nil || op != OpText || string(data) != "after-ping" {
		t.Fatalf("after ping: %d %q %v", op, data, err)
	}
	// server's auto-pong is waiting for client; next client ReadMessage consumes
	// pong silently then gets server text.
	if err := server.WriteMessage(OpText, []byte("pong-then-text")); err != nil {
		t.Fatal(err)
	}
	op, data, err = client.ReadMessage()
	if err != nil || string(data) != "pong-then-text" {
		t.Fatalf("client after pong: %d %q %v", op, data, err)
	}
	// close semantics
	if err := client.WriteClose([]byte{0x03, 0xE8}); err != nil {
		t.Fatal(err)
	}
	op, _, err = server.ReadMessage()
	if err != nil || op != OpClose {
		t.Fatalf("close: %d %v", op, err)
	}
	if err := server.WriteMessage(OpPing, nil); !errors.Is(err, ErrProtocol) {
		t.Fatalf("WriteMessage ping must be rejected: %v", err)
	}
	if err := server.WritePing(make([]byte, 126)); !errors.Is(err, ErrProtocol) {
		t.Fatalf("oversized ping conn: %v", err)
	}
}

func TestBadHandshakeOverTCP(t *testing.T) {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	done := make(chan error, 1)
	go func() {
		conn, err := ln.Accept()
		if err != nil {
			done <- err
			return
		}
		defer conn.Close()
		_, err = ServeWebSocket(conn)
		done <- err
	}()
	raw, err := net.DialTimeout("tcp", ln.Addr().String(), 3*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	defer raw.Close()
	fmt.Fprint(raw, "GET / HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\n\r\n")
	select {
	case err := <-done:
		if err == nil {
			t.Fatal("expected handshake failure (missing key)")
		}
	case <-time.After(3 * time.Second):
		t.Fatal("handshake timeout")
	}
}

func TestSSECodec(t *testing.T) {
	var buf bytes.Buffer
	if err := EncodeSSE(&buf, SSEEvent{ID: "42", Event: "update", Data: "line1\nline2", Retry: 3000, RetrySet: true}); err != nil {
		t.Fatal(err)
	}
	if err := EncodeHeartbeat(&buf); err != nil {
		t.Fatal(err)
	}
	if err := EncodeSSE(&buf, SSEEvent{Data: ""}); err != nil {
		t.Fatal(err)
	}
	if err := EncodeSSE(&buf, SSEEvent{ID: "bad\nid", Data: "x"}); err == nil {
		t.Fatal("newline in id must error")
	}
	if err := EncodeSSE(&buf, SSEEvent{Retry: -1, RetrySet: true, Data: "x"}); err == nil {
		t.Fatal("negative retry must error")
	}
	dec := NewSSEDecoder(&buf)
	ev1, err := dec.Next()
	if err != nil || ev1.ID != "42" || ev1.Event != "update" || ev1.Data != "line1\nline2" || !ev1.RetrySet || ev1.Retry != 3000 {
		t.Fatalf("ev1: %+v %v", ev1, err)
	}
	if dec.LastID() != "42" || dec.Retry() != 3000 {
		t.Fatalf("decoder state: %q %d", dec.LastID(), dec.Retry())
	}
	ev2, err := dec.Next() // heartbeat skipped
	if err != nil || ev2.Event != "message" || ev2.Data != "" {
		t.Fatalf("ev2 after heartbeat: %+v %v", ev2, err)
	}
	if _, err := dec.Next(); !errors.Is(err, io.EOF) {
		t.Fatalf("expected EOF, got %v", err)
	}
	// Lenient decoding: unknown field, retry garbage, id with NUL ignored, no-colon field.
	raw := "foo: bar\nretry: abc\nid: a\x00b\ndata: hi\nbarefield\n\ndata: second\n\n"
	dec2 := NewSSEDecoder(strings.NewReader(raw))
	e1, err := dec2.Next()
	if err != nil || e1.Data != "hi" || e1.ID != "" {
		t.Fatalf("lenient e1: %+v %v", e1, err)
	}
	e2, err := dec2.Next()
	if err != nil || e2.Data != "second" {
		t.Fatalf("e2: %+v %v", e2, err)
	}
	// CRLF line endings.
	dec3 := NewSSEDecoder(strings.NewReader("data: crlf\r\n\r\n"))
	e3, err := dec3.Next()
	if err != nil || e3.Data != "crlf" {
		t.Fatalf("crlf: %+v %v", e3, err)
	}
	// Empty stream -> EOF.
	if _, err := NewSSEDecoder(strings.NewReader("")).Next(); !errors.Is(err, io.EOF) {
		t.Fatalf("empty SSE: %v", err)
	}
}

func TestQUICStreamSimNoCrossStreamHoL(t *testing.T) {
	s1 := []byte(strings.Repeat("A", 100))
	s2 := []byte(strings.Repeat("B", 100))
	s3 := []byte("short")
	streams := map[uint64][]byte{1: s1, 2: s2, 3: s3}
	delivered, complete, err := SimulateStreams(streams, 30, func(p Packet) bool {
		return p.StreamID == 1 && p.Seq == 0 // lose stream1's first packet only
	})
	if err != nil {
		t.Fatal(err)
	}
	if !complete[2] || !bytes.Equal(delivered[2], s2) {
		t.Fatalf("stream2 must complete despite stream1 loss: complete=%v len=%d", complete, len(delivered[2]))
	}
	if complete[1] || len(delivered[1]) != 0 {
		t.Fatalf("stream1 blocked at hole: complete=%v len=%d", complete[1], len(delivered[1]))
	}
	if !complete[3] || !bytes.Equal(delivered[3], s3) {
		t.Fatalf("stream3: %v", complete)
	}
	// No loss: all complete and byte-identical.
	d2, c2, err := SimulateStreams(streams, 30, nil)
	if err != nil {
		t.Fatal(err)
	}
	for id, want := range streams {
		if !c2[id] || !bytes.Equal(d2[id], want) {
			t.Fatalf("no-loss stream %d incomplete", id)
		}
	}
	// Loss in middle of stream2: prefix delivered, stream1/3 unaffected.
	d3, c3, _ := SimulateStreams(streams, 30, func(p Packet) bool { return p.StreamID == 2 && p.Seq == 1 })
	if c3[2] || len(d3[2]) != 30 || !c3[1] || !c3[3] {
		t.Fatalf("mid-loss: c3=%v len2=%d", c3, len(d3[2]))
	}
	if _, _, err := SimulateStreams(streams, 0, nil); err == nil {
		t.Fatal("chunk 0 must error")
	}
}

func TestReassemblerOutOfOrderAndLossyChannel(t *testing.T) {
	pkts, err := SplitStream(7, []byte("0123456789"), 3)
	if err != nil || len(pkts) != 4 || !pkts[3].FIN || pkts[2].Offset != 6 {
		t.Fatalf("split: %+v %v", pkts, err)
	}
	if p2, _ := SplitStream(9, nil, 4); len(p2) != 1 || !p2[0].FIN {
		t.Fatalf("empty split: %+v", p2)
	}
	if _, err := SplitStream(1, []byte("x"), 0); err == nil {
		t.Fatal("chunk 0 must error")
	}
	ra := NewReassembler()
	// Deliver out of order: 2,0,3(fin),1
	for _, idx := range []int{2, 0, 3, 1} {
		if err := ra.Receive(pkts[idx]); err != nil {
			t.Fatal(err)
		}
	}
	if !ra.StreamComplete(7) || string(ra.ReadStream(7)) != "0123456789" {
		t.Fatalf("reassembled: %q complete=%v", ra.ReadStream(7), ra.StreamComplete(7))
	}
	if len(ra.MissingSeqs(7)) != 0 {
		t.Fatalf("missing after complete: %v", ra.MissingSeqs(7))
	}
	ra2 := NewReassembler()
	_ = ra2.Receive(pkts[1])
	if got := ra2.MissingSeqs(7); len(got) == 0 || got[0] != 0 {
		t.Fatalf("missing at hole: %v", got)
	}
	if ra2.StreamComplete(7) || len(ra2.ReadStream(7)) != 0 {
		t.Fatal("stream with hole must not deliver/complete")
	}
	if err := ra2.Receive(Packet{StreamID: 7, Seq: -1}); err == nil {
		t.Fatal("negative seq must error")
	}
	// Seeded lossy channel: deterministic drop decisions.
	ch1 := NewLossyChannel(42, 0.5)
	ch2 := NewLossyChannel(42, 0.5)
	rng := rand.New(rand.NewSource(42))
	_ = rng
	surv1, surv2 := ch1.SendAll(pkts), ch2.SendAll(pkts)
	if len(surv1) != len(surv2) || len(ch1.Dropped()) != len(ch2.Dropped()) {
		t.Fatal("seeded channel not deterministic")
	}
	if len(surv1)+len(ch1.Dropped()) != len(pkts) {
		t.Fatal("survived+dropped != sent")
	}
	none := NewLossyChannel(1, 0)
	if len(none.SendAll(pkts)) != len(pkts) || len(none.Dropped()) != 0 {
		t.Fatal("0% drop channel must pass all")
	}
	all := NewLossyChannel(1, 1)
	if len(all.SendAll(pkts)) != 0 {
		t.Fatal("100% drop channel must drop all")
	}
}

func BenchmarkWriteReadFrame(b *testing.B) {
	payload := []byte(strings.Repeat("x", 1024))
	key := [4]byte{1, 2, 3, 4}
	b.ReportAllocs()
	for i := 0; i < b.N; i++ {
		var buf bytes.Buffer
		buf.Grow(2048)
		if err := WriteFrame(&buf, true, OpBinary, payload, true, key); err != nil {
			b.Fatal(err)
		}
		if _, err := ReadFrame(&buf, true); err != nil {
			b.Fatal(err)
		}
	}
}

func BenchmarkSimulateStreams(b *testing.B) {
	streams := map[uint64][]byte{1: bytes.Repeat([]byte("a"), 4096), 2: bytes.Repeat([]byte("b"), 4096)}
	b.ReportAllocs()
	for i := 0; i < b.N; i++ {
		if _, _, err := SimulateStreams(streams, 256, nil); err != nil {
			b.Fatal(err)
		}
	}
}
