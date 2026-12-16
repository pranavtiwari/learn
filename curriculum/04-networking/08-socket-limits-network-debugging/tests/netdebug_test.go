package netdebug

import (
	"errors"
	"fmt"
	"strings"
	"sync"
	"testing"
)

func TestCIDRArithmeticAndEdges(t *testing.T) {
	c, err := ParseCIDR("10.20.30.55/24")
	if err != nil {
		t.Fatalf("ParseCIDR: %v", err)
	}
	if got := c.NetworkAddress(); got == nil || got.String() != "10.20.30.0" {
		t.Fatalf("NetworkAddress = %v, want 10.20.30.0", got)
	}
	if got := c.BroadcastAddress(); got == nil || got.String() != "10.20.30.255" {
		t.Fatalf("BroadcastAddress = %v, want 10.20.30.255", got)
	}
	if got := c.FirstUsable(); got == nil || got.String() != "10.20.30.1" {
		t.Fatalf("FirstUsable = %v, want 10.20.30.1", got)
	}
	if got := c.LastUsable(); got == nil || got.String() != "10.20.30.254" {
		t.Fatalf("LastUsable = %v, want 10.20.30.254", got)
	}
	if c.NumAddresses() != 256 || c.UsableHosts() != 254 {
		t.Fatalf("counts = (%d, %d), want (256, 254)", c.NumAddresses(), c.UsableHosts())
	}
	if !c.Contains("10.20.30.1") || !c.Contains("10.20.30.254") || c.Contains("10.20.31.1") || c.Contains("invalid") || c.Contains("2001:db8::1") {
		t.Fatal("Contains returned unexpected result")
	}

	// /31 point-to-point link (RFC 3021): both addresses usable.
	p2p, err := ParseCIDR("192.168.10.4/31")
	if err != nil {
		t.Fatalf("ParseCIDR /31: %v", err)
	}
	if got := p2p.FirstUsable(); got == nil || got.String() != "192.168.10.4" {
		t.Fatalf("/31 FirstUsable = %v, want 192.168.10.4", got)
	}
	if got := p2p.LastUsable(); got == nil || got.String() != "192.168.10.5" {
		t.Fatalf("/31 LastUsable = %v, want 192.168.10.5", got)
	}
	if p2p.NumAddresses() != 2 || p2p.UsableHosts() != 2 {
		t.Fatalf("/31 counts = (%d, %d), want (2, 2)", p2p.NumAddresses(), p2p.UsableHosts())
	}

	// /32 host route.
	host, err := ParseCIDR("172.16.0.9/32")
	if err != nil {
		t.Fatalf("ParseCIDR /32: %v", err)
	}
	if got := host.FirstUsable(); got == nil || got.String() != "172.16.0.9" {
		t.Fatalf("/32 FirstUsable = %v, want 172.16.0.9", got)
	}
	if got := host.LastUsable(); got == nil || got.String() != "172.16.0.9" {
		t.Fatalf("/32 LastUsable = %v, want 172.16.0.9", got)
	}
	if host.NumAddresses() != 1 || host.UsableHosts() != 1 {
		t.Fatalf("/32 counts = (%d, %d), want (1, 1)", host.NumAddresses(), host.UsableHosts())
	}

	// /0 full IPv4 space.
	all, err := ParseCIDR("0.0.0.0/0")
	if err != nil {
		t.Fatalf("ParseCIDR /0: %v", err)
	}
	if all.NumAddresses() != uint64(1)<<32 || all.UsableHosts() != (uint64(1)<<32)-2 {
		t.Fatalf("/0 counts wrong: (%d, %d)", all.NumAddresses(), all.UsableHosts())
	}

	// Invalid / IPv6 CIDRs must fail.
	for _, bad := range []string{"", "10.0.0.1", "10.0.0.1/33", "2001:db8::/32"} {
		if _, err := ParseCIDR(bad); err == nil {
			t.Fatalf("ParseCIDR(%q) expected error", bad)
		}
	}
}

func TestConntrackNATAndConcurrency(t *testing.T) {
	tbl := NewConntrackTable("203.0.113.10")

	// First outbound mapping preserves insidePort if free.
	m1, err := tbl.TranslateOutbound("TCP", "10.0.1.5", 5000, "93.184.216.34", 443)
	if err != nil {
		t.Fatalf("TranslateOutbound m1: %v", err)
	}
	if m1.Proto != "tcp" || m1.OutsideIP != "203.0.113.10" || m1.OutsidePort != 5000 {
		t.Fatalf("unexpected m1: %+v", m1)
	}

	// Idempotent lookup/repeat translation for same 5-tuple.
	m1Again, err := tbl.TranslateOutbound("tcp", "10.0.1.5", 5000, "93.184.216.34", 443)
	if err != nil || m1Again != m1 || tbl.Len() != 1 {
		t.Fatalf("idempotent TranslateOutbound failed: %+v err=%v len=%d", m1Again, err, tbl.Len())
	}

	// Collision on outsidePort 5000 allocates deterministic port >= 40000.
	m2, err := tbl.TranslateOutbound("tcp", "10.0.1.6", 5000, "93.184.216.34", 443)
	if err != nil || m2.OutsidePort != 40000 {
		t.Fatalf("m2 collision allocation: %+v err=%v", m2, err)
	}
	m3, err := tbl.TranslateOutbound("tcp", "10.0.1.7", 5000, "93.184.216.34", 443)
	if err != nil || m3.OutsidePort != 40001 {
		t.Fatalf("m3 collision allocation: %+v err=%v", m3, err)
	}

	// UDP port 5000 is distinct from TCP port 5000.
	mUDP, err := tbl.TranslateOutbound("udp", "10.0.1.6", 5000, "8.8.8.8", 53)
	if err != nil || mUDP.OutsidePort != 5000 {
		t.Fatalf("UDP port 5000 should not collide with TCP: %+v err=%v", mUDP, err)
	}

	// Inbound and Lookup.
	if got, ok := tbl.TranslateInbound("tcp", 40000); !ok || got != m2 {
		t.Fatalf("TranslateInbound(40000) = (%+v, %v)", got, ok)
	}
	if _, ok := tbl.TranslateInbound("tcp", 49999); ok {
		t.Fatal("TranslateInbound on unused port must return false")
	}
	if got, ok := tbl.Lookup("tcp", "10.0.1.5", 5000, "93.184.216.34", 443); !ok || got != m1 {
		t.Fatalf("Lookup m1 = (%+v, %v)", got, ok)
	}

	// Expire frees outside port 40000 for reuse.
	if !tbl.ExpireOutbound("tcp", "10.0.1.6", 5000, "93.184.216.34", 443) {
		t.Fatal("ExpireOutbound m2 returned false")
	}
	if tbl.ExpireOutbound("tcp", "10.0.1.6", 5000, "93.184.216.34", 443) {
		t.Fatal("double ExpireOutbound must return false")
	}
	if tbl.Len() != 3 {
		t.Fatalf("Len after expire = %d, want 3", tbl.Len())
	}
	mReused, err := tbl.TranslateOutbound("tcp", "10.0.1.8", 5000, "93.184.216.34", 443)
	if err != nil || mReused.OutsidePort != 40000 {
		t.Fatalf("freed port 40000 should be reused: %+v err=%v", mReused, err)
	}

	// Validation errors.
	if _, err := tbl.TranslateOutbound("", "10.0.1.5", 5000, "93.184.216.34", 443); err == nil {
		t.Fatal("empty proto must error")
	}
	if _, err := tbl.TranslateOutbound("tcp", "bad-ip", 5000, "93.184.216.34", 443); err == nil {
		t.Fatal("bad insideIP must error")
	}
	if _, err := tbl.TranslateOutbound("tcp", "10.0.1.5", 0, "93.184.216.34", 443); err == nil {
		t.Fatal("port 0 must error")
	}
	if _, err := NewConntrackTable("not-an-ip").TranslateOutbound("tcp", "10.0.1.5", 5000, "93.184.216.34", 443); err == nil {
		t.Fatal("invalid outsideIP must error")
	}

	// Race-detector stress test.
	var wg sync.WaitGroup
	for g := 0; g < 8; g++ {
		wg.Add(1)
		go func(id int) {
			defer wg.Done()
			for i := 0; i < 20; i++ {
				inIP := fmt.Sprintf("10.1.%d.%d", id, i+1)
				m, err := tbl.TranslateOutbound("tcp", inIP, 10000+i, "1.1.1.1", 443)
				if err != nil {
					t.Errorf("concurrent TranslateOutbound: %v", err)
					return
				}
				if _, ok := tbl.TranslateInbound("tcp", m.OutsidePort); !ok {
					t.Errorf("concurrent TranslateInbound missing port %d", m.OutsidePort)
					return
				}
			}
		}(g)
	}
	wg.Wait()
}

func TestMTUAndFragmentation(t *testing.T) {
	if NeedsFragmentation(1500, 1500) {
		t.Fatal("1500B packet on 1500B MTU should not need fragmentation")
	}
	if !NeedsFragmentation(1501, 1500) {
		t.Fatal("1501B packet on 1500B MTU needs fragmentation")
	}
	if NeedsFragmentation(100, 0) {
		t.Fatal("zero MTU should return false")
	}

	cases := []struct {
		size int
		mtu  int
		want int
	}{
		{1480, 1500, 1},
		{1481, 1500, 2},
		{3000, 1500, 3},
		{552, 576, 1},
		{553, 576, 2},
	}
	for _, tc := range cases {
		got, err := FragmentCount(tc.size, tc.mtu)
		if err != nil || got != tc.want {
			t.Fatalf("FragmentCount(%d, %d) = (%d, %v), want (%d, nil)", tc.size, tc.mtu, got, err, tc.want)
		}
	}
	for _, bad := range [][2]int{{0, 1500}, {-10, 1500}, {100, 28}, {100, 20}} {
		if _, err := FragmentCount(bad[0], bad[1]); err == nil {
			t.Fatalf("FragmentCount(%d, %d) expected error", bad[0], bad[1])
		}
	}
}

func TestSSParserAndEphemeralUsage(t *testing.T) {
	ssOut := `
State      Recv-Q Send-Q Local Address:Port  Peer Address:Port Process
ESTAB      0      128    10.0.1.15:41000     10.0.2.20:5432  users:(("api",pid=421,fd=19))
TIME-WAIT  0      0      10.0.1.15:41001     10.0.2.20:5432
TIME-WAIT  0      0      10.0.1.15:41001     10.0.2.21:5432
CLOSE-WAIT 32     0      [::1]:8080          [::1]:51234     users:(("worker",pid=99,fd=7))
LISTEN     0      128    *:443               *:*
`
	entries, err := ParseSS(ssOut)
	if err != nil {
		t.Fatalf("ParseSS: %v", err)
	}
	if len(entries) != 5 {
		t.Fatalf("len(entries) = %d, want 5", len(entries))
	}
	if entries[0].State != "ESTAB" || entries[0].SendQ != 128 || entries[0].LocalPort != 41000 || entries[0].Process != "api" || entries[0].PID != 421 || entries[0].FD != 19 {
		t.Fatalf("unexpected entry[0]: %+v", entries[0])
	}
	if entries[3].LocalAddr != "::1" || entries[3].LocalPort != 8080 || entries[3].Process != "worker" {
		t.Fatalf("unexpected IPv6 entry[3]: %+v", entries[3])
	}
	if entries[4].LocalAddr != "*" || entries[4].LocalPort != 443 || entries[4].PeerPort != 0 {
		t.Fatalf("unexpected wildcard entry[4]: %+v", entries[4])
	}

	counts := CountByState(entries)
	if counts["TIME-WAIT"] != 2 || counts["ESTAB"] != 1 || counts["CLOSE-WAIT"] != 1 {
		t.Fatalf("CountByState = %v", counts)
	}
	keys := SortedKeys(counts)
	if len(keys) != 4 || keys[0] != "CLOSE-WAIT" || keys[3] != "TIME-WAIT" {
		t.Fatalf("SortedKeys = %v", keys)
	}

	// Ephemeral ports in [41000, 41009] (total 10): distinct ports 41000, 41001 (used=2).
	used, total, ex := EphemeralUsage(entries, 41000, 41009, 2)
	if used != 2 || total != 10 || !ex {
		t.Fatalf("EphemeralUsage threshold=2: (%d, %d, %v), want (2, 10, true)", used, total, ex)
	}
	// Default threshold (90% of 10 = 9): not exhausted.
	used, total, ex = EphemeralUsage(entries, 41000, 41009, 0)
	if used != 2 || total != 10 || ex {
		t.Fatalf("EphemeralUsage default: (%d, %d, %v), want (2, 10, false)", used, total, ex)
	}
	if u, tot, ex := EphemeralUsage(entries, 50000, 40000, 1); u != 0 || tot != 0 || ex {
		t.Fatalf("inverted range should return (0,0,false): (%d,%d,%v)", u, tot, ex)
	}

	for _, bad := range []string{
		"ESTAB 0 0 10.0.0.1:80",
		"ESTAB bad 0 10.0.0.1:80 10.0.0.2:443",
		"ESTAB 0 0 noport 10.0.0.2:443",
	} {
		if _, err := ParseSS(bad); err == nil {
			t.Fatalf("ParseSS(%q) expected error", bad)
		}
	}
}

func TestDigParserAndCNAMEChain(t *testing.T) {
	digOut := `
; <<>> DiG 9.18.1 <<>> api.example.com
;; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 12345
;; flags: qr rd ra; QUERY: 1, ANSWER: 3, AUTHORITY: 0, ADDITIONAL: 1

;; QUESTION SECTION:
;api.example.com.               IN      A

;; ANSWER SECTION:
api.example.com.        60      IN      CNAME   edge.cdn.net.
edge.cdn.net.           120     IN      CNAME   lb.cdn.net.
lb.cdn.net.             30      IN      A       93.184.216.34

;; Query time: 18 msec
;; SERVER: 10.0.0.2#53(10.0.0.2) (UDP)
`
	res, err := ParseDig(digOut)
	if err != nil {
		t.Fatalf("ParseDig: %v", err)
	}
	if res.Status != "NOERROR" || res.Question != "api.example.com." || res.QueryTimeMs != 18 || res.Server != "10.0.0.2" {
		t.Fatalf("unexpected DigResult: %+v", res)
	}
	if len(res.Answers) != 3 || res.Answers[2].Type != "A" || res.Answers[2].Data != "93.184.216.34" {
		t.Fatalf("unexpected Answers: %+v", res.Answers)
	}

	final, chain, err := FollowCNAME(res.Answers, "API.Example.COM.")
	if err != nil {
		t.Fatalf("FollowCNAME: %v", err)
	}
	if final != "lb.cdn.net" || len(chain) != 3 || chain[0] != "api.example.com" || chain[2] != "lb.cdn.net" {
		t.Fatalf("FollowCNAME = (%q, %v)", final, chain)
	}

	// CNAME loop detection.
	loopAnswers := []DNSAnswer{
		{Name: "a.example.com.", Type: "CNAME", Data: "b.example.com."},
		{Name: "b.example.com.", Type: "CNAME", Data: "a.example.com."},
	}
	if _, _, err := FollowCNAME(loopAnswers, "a.example.com"); !errors.Is(err, ErrCNAMELoop) {
		t.Fatalf("expected ErrCNAMELoop, got %v", err)
	}

	for _, bad := range []string{
		"not dig output",
		";; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 1\n;; ANSWER SECTION:\nbad line\n",
		";; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 1\n;; ANSWER SECTION:\na. IN A 1.2.3.4\n",
	} {
		if _, err := ParseDig(bad); err == nil {
			t.Fatalf("ParseDig(%q) expected error", bad)
		}
	}
}

func TestTcpdumpParser(t *testing.T) {
	dump := `
tcpdump: verbose output suppressed, use -v[v]... for full protocol decode
12:00:01.000100 IP 10.0.1.5.51234 > 93.184.216.34.443: Flags [S], seq 1000, win 64240, length 0
12:00:01.015200 IP6 ::1.51234 > ::1.443: Flags [S], length 0
12:00:01.020300 IP 10.0.1.5.51234 > 93.184.216.34.443: Flags [P.], seq 1001:1129, ack 1, length 128
`
	pkts, err := ParseTcpdump(dump)
	if err != nil {
		t.Fatalf("ParseTcpdump: %v", err)
	}
	if len(pkts) != 2 {
		t.Fatalf("len(pkts) = %d, want 2 (IP6 skipped)", len(pkts))
	}
	if pkts[0].SrcIP != "10.0.1.5" || pkts[0].SrcPort != 51234 || pkts[0].DstIP != "93.184.216.34" || pkts[0].DstPort != 443 || pkts[0].Flags != "S" || pkts[0].Seq != 1000 || pkts[0].Length != 0 {
		t.Fatalf("unexpected pkt[0]: %+v", pkts[0])
	}
	if pkts[1].Flags != "P." || pkts[1].Seq != 1001 || pkts[1].Length != 128 {
		t.Fatalf("unexpected pkt[1]: %+v", pkts[1])
	}

	for _, bad := range []string{
		"12:00:01.000 IP short",
		"12:00:01.000 IP 10.0.1.5.80 10.0.1.6.443: Flags [S], seq 1, length 0",
		"12:00:01.000 IP 10.0.1.5.badport > 10.0.1.6.443: Flags [S], seq 1, length 0",
	} {
		if _, err := ParseTcpdump(bad); err == nil {
			t.Fatalf("ParseTcpdump(%q) expected error", bad)
		}
	}
}

func TestCurlVerboseParser(t *testing.T) {
	curlOut := `*   Trying 93.184.216.34:443...
* Connected to api.example.com (93.184.216.34) port 443
* SSL connection using TLSv1.3 / TLS_AES_256_GCM_SHA384
> GET /health HTTP/1.1
> Host: api.example.com
< HTTP/1.1 503 Service Unavailable
< Retry-After: 5
`
	ct, err := ParseCurlVerbose(curlOut)
	if err != nil {
		t.Fatalf("ParseCurlVerbose: %v", err)
	}
	if ct.DNSResolved != "93.184.216.34" || ct.ConnectedTo != "api.example.com" {
		t.Fatalf("DNS/Conn = (%q, %q)", ct.DNSResolved, ct.ConnectedTo)
	}
	if !ct.TLS || !strings.HasPrefix(ct.TLSVersion, "TLS") {
		t.Fatalf("TLS fields = (%v, %q)", ct.TLS, ct.TLSVersion)
	}
	if ct.SentRequest != "GET /health HTTP/1.1" || ct.HTTPVersion != "HTTP/1.1" || ct.StatusCode != 503 {
		t.Fatalf("HTTP fields = (%q, %q, %d)", ct.SentRequest, ct.HTTPVersion, ct.StatusCode)
	}
	if ct.Headers["retry-after"] != "5" || len(ct.Evidence) != 3 {
		t.Fatalf("Headers/Evidence = (%v, %d)", ct.Headers, len(ct.Evidence))
	}

	if _, err := ParseCurlVerbose("plain non-verbose text"); err == nil {
		t.Fatal("non-verbose curl text must error")
	}
}

func TestDiagnoseExhaustionAndAllLayers(t *testing.T) {
	if d := DiagnoseExhaustion(nil); d.Layer != "none" || d.Severity != "ok" {
		t.Fatalf("empty DiagnoseExhaustion: %+v", d)
	}

	var twLines []string
	for i := 0; i < 12; i++ {
		twLines = append(twLines, fmt.Sprintf("TIME_WAIT 0 0 10.0.1.5:%d 10.0.2.9:5432", 40000+i))
	}
	twLines = append(twLines, "ESTAB 0 0 10.0.1.5:41000 10.0.2.9:5432")
	ssTimeWait := strings.Join(twLines, "\n")

	entries, err := ParseSS(ssTimeWait)
	if err != nil {
		t.Fatalf("ParseSS time_wait: %v", err)
	}
	if d := DiagnoseExhaustion(entries); d.Layer != "socket-exhaustion" || d.Severity != "critical" {
		t.Fatalf("DiagnoseExhaustion TIME_WAIT = %+v", d)
	}

	healthyDig := ";; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 1\n;; QUESTION SECTION:\n;api.internal. IN A\n;; ANSWER SECTION:\napi.internal. 30 IN A 10.0.2.9\n"
	cnameLoopDig := ";; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 2\n;; QUESTION SECTION:\n;a.internal. IN A\n;; ANSWER SECTION:\na.internal. 30 IN CNAME b.internal.\nb.internal. 30 IN CNAME a.internal.\n"
	nxdomainDig := ";; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN, id: 3\n"

	cases := []struct {
		name     string
		ss       string
		dig      string
		tcpdump  string
		curl     string
		wantLyr  string
		wantSev  string
		evSubstr string
	}{
		{
			name:     "cname loop beats curl 503",
			dig:      cnameLoopDig,
			curl:     "< HTTP/1.1 503 Service Unavailable\n",
			wantLyr:  "dns",
			wantSev:  "critical",
			evSubstr: "CNAME",
		},
		{
			name:     "nxdomain",
			dig:      nxdomainDig,
			wantLyr:  "dns",
			wantSev:  "critical",
			evSubstr: "NXDOMAIN",
		},
		{
			name:     "curl dns error",
			dig:      healthyDig,
			curl:     "* Could not resolve host: missing.internal\n",
			wantLyr:  "dns",
			wantSev:  "critical",
			evSubstr: "Could not resolve host",
		},
		{
			name:     "tls beats socket and http",
			ss:       ssTimeWait,
			dig:      healthyDig,
			curl:     "* SSL certificate problem: certificate has expired\n< HTTP/1.1 500 Internal Error\n",
			wantLyr:  "tls",
			wantSev:  "critical",
			evSubstr: "certificate has expired",
		},
		{
			name:     "ss time_wait exhaustion",
			ss:       ssTimeWait,
			dig:      healthyDig,
			wantLyr:  "socket-exhaustion",
			wantSev:  "critical",
			evSubstr: "TIME_WAIT",
		},
		{
			name:     "mtu fragmentation in tcpdump",
			dig:      healthyDig,
			tcpdump:  "12:00:01.000 IP 10.0.2.1 > 10.0.1.5: ICMP 10.0.2.9 unreachable - need to frag (mtu 1400)\n",
			wantLyr:  "routing",
			wantSev:  "warning",
			evSubstr: "need to frag",
		},
		{
			name:     "connection refused reachability",
			dig:      healthyDig,
			curl:     "* connect to 10.0.2.9 port 8080 failed: Connection refused\n",
			wantLyr:  "reachability",
			wantSev:  "critical",
			evSubstr: "Connection refused",
		},
		{
			name:     "http 502 server error",
			dig:      healthyDig,
			curl:     "* Connected to api.internal (10.0.2.9) port 443\n< HTTP/1.1 502 Bad Gateway\n",
			wantLyr:  "http",
			wantSev:  "critical",
			evSubstr: "502",
		},
		{
			name:     "http 404 client error",
			dig:      healthyDig,
			curl:     "* Connected to api.internal (10.0.2.9) port 443\n< HTTP/1.1 404 Not Found\n",
			wantLyr:  "http",
			wantSev:  "warning",
			evSubstr: "404",
		},
		{
			name:     "healthy 200",
			dig:      healthyDig,
			curl:     "* Connected to api.internal (10.0.2.9) port 443\n< HTTP/1.1 200 OK\n",
			wantLyr:  "none",
			wantSev:  "ok",
			evSubstr: "200",
		},
		{
			name:    "insufficient evidence",
			wantLyr: "reachability",
			wantSev: "warning",
		},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			d := Diagnose(tc.ss, tc.dig, tc.tcpdump, tc.curl)
			if d.Layer != tc.wantLyr || d.Severity != tc.wantSev {
				t.Fatalf("Diagnose = %+v, want layer=%q severity=%q", d, tc.wantLyr, tc.wantSev)
			}
			if tc.evSubstr != "" && !strings.Contains(d.Evidence, tc.evSubstr) {
				t.Fatalf("Evidence = %q, want substring %q", d.Evidence, tc.evSubstr)
			}
		})
	}

	if got := EvidenceLine("alpha\nbeta line\ngamma", "beta"); got != "beta line" {
		t.Fatalf("EvidenceLine = %q, want %q", got, "beta line")
	}
	if got := EvidenceLine("alpha\nbeta", "missing"); got != "" {
		t.Fatalf("EvidenceLine missing = %q, want empty", got)
	}
}

func BenchmarkConntrackTranslate(b *testing.B) {
	tbl := NewConntrackTable("203.0.113.10")
	b.ReportAllocs()
	for i := 0; i < b.N; i++ {
		port := 1024 + (i % 5000)
		if _, err := tbl.TranslateOutbound("tcp", "10.0.1.5", port, "93.184.216.34", 443); err != nil {
			b.Fatal(err)
		}
	}
}

func BenchmarkParseSSAndDiagnose(b *testing.B) {
	var sb strings.Builder
	sb.WriteString("State Recv-Q Send-Q Local Address:Port Peer Address:Port Process\n")
	for i := 0; i < 60; i++ {
		fmt.Fprintf(&sb, "TIME_WAIT 0 0 10.0.1.5:%d 10.0.2.9:5432\n", 40000+i)
	}
	ssOut := sb.String()
	digOut := ";; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 1\n;; QUESTION SECTION:\n;api.internal. IN A\n;; ANSWER SECTION:\napi.internal. 30 IN A 10.0.2.9\n"
	curlOut := "* Connected to api.internal (10.0.2.9) port 443\n< HTTP/1.1 503 Service Unavailable\n"

	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		d := Diagnose(ssOut, digOut, "", curlOut)
		if d.Layer == "" {
			b.Fatal("empty diagnosis")
		}
	}
}
