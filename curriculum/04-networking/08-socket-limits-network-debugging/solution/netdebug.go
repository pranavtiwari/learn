package netdebug

import (
	"errors"
	"fmt"
	"math"
	"net"
	"sort"
	"strconv"
	"strings"
	"sync"
)

var errNotImplemented = errors.New("TODO: not implemented")

// ErrCNAMELoop is returned when CNAME following cycles.
var ErrCNAMELoop = errors.New("CNAME loop detected")

// --- CIDR arithmetic ---

// CIDR is a parsed IPv4 CIDR block.
type CIDR struct {
	IP        net.IP
	Network   net.IP
	PrefixLen int
	Mask      net.IPMask
}

// ParseCIDR parses an IPv4 CIDR such as "10.0.0.0/24".
func ParseCIDR(s string) (CIDR, error) {
	ip, ipnet, err := net.ParseCIDR(strings.TrimSpace(s))
	if err != nil {
		return CIDR{}, err
	}
	ip4 := ip.To4()
	if ip4 == nil {
		return CIDR{}, fmt.Errorf("not an IPv4 CIDR: %q", s)
	}
	ones, bits := ipnet.Mask.Size()
	if bits != 32 {
		return CIDR{}, fmt.Errorf("not an IPv4 CIDR: %q", s)
	}
	network := ipnet.IP.To4()
	return CIDR{IP: append(net.IP(nil), ip4...), Network: append(net.IP(nil), network...), PrefixLen: ones, Mask: append(net.IPMask(nil), ipnet.Mask...)}, nil
}

func ipToUint32(ip net.IP) uint32 {
	v4 := ip.To4()
	return binaryOf(v4)
}

func binaryOf(v4 net.IP) uint32 {
	if len(v4) != 4 {
		return 0
	}
	return uint32(v4[0])<<24 | uint32(v4[1])<<16 | uint32(v4[2])<<8 | uint32(v4[3])
}

func uint32ToIP(v uint32) net.IP {
	return net.IPv4(byte(v>>24), byte(v>>16), byte(v>>8), byte(v))
}

// NetworkAddress returns the masked network address.
func (c CIDR) NetworkAddress() net.IP {
	return append(net.IP(nil), c.Network.To4()...)
}

// BroadcastAddress returns the last address in the block.
func (c CIDR) BroadcastAddress() net.IP {
	if c.PrefixLen >= 32 {
		return append(net.IP(nil), c.Network.To4()...)
	}
	hostBits := uint(32 - c.PrefixLen)
	bcast := ipToUint32(c.Network) | uint32((uint64(1)<<hostBits)-1)
	return uint32ToIP(bcast)
}

// FirstUsable returns the first usable host address.
// /32: the address itself. /31: the network address (RFC 3021).
// Otherwise network+1.
func (c CIDR) FirstUsable() net.IP {
	if c.PrefixLen >= 31 {
		return append(net.IP(nil), c.Network.To4()...)
	}
	return uint32ToIP(ipToUint32(c.Network) + 1)
}

// LastUsable returns the last usable host address.
// /32: the address itself. /31: the broadcast address.
// Otherwise broadcast-1.
func (c CIDR) LastUsable() net.IP {
	if c.PrefixLen >= 31 {
		return c.BroadcastAddress()
	}
	return uint32ToIP(ipToUint32(c.BroadcastAddress()) - 1)
}

// Contains reports whether ipStr (IPv4) is inside the block.
func (c CIDR) Contains(ipStr string) bool {
	ip := net.ParseIP(strings.TrimSpace(ipStr))
	if ip == nil || ip.To4() == nil {
		return false
	}
	ones, bits := c.Mask.Size()
	_ = ones
	_ = bits
	if len(c.Mask) != 4 {
		return false
	}
	for i := 0; i < 4; i++ {
		if ip.To4()[i]&c.Mask[i] != c.Network.To4()[i]&c.Mask[i] {
			return false
		}
	}
	return true
}

// NumAddresses returns 2^(32-prefix).
func (c CIDR) NumAddresses() uint64 {
	return uint64(1) << uint(32-c.PrefixLen)
}

// UsableHosts returns NumAddresses-2, except /31 => 2 and /32 => 1.
func (c CIDR) UsableHosts() uint64 {
	switch {
	case c.PrefixLen >= 32:
		return 1
	case c.PrefixLen == 31:
		return 2
	default:
		return c.NumAddresses() - 2
	}
}

// --- NAT / conntrack ---

// NATMapping is one translation entry.
type NATMapping struct {
	Proto       string
	InsideIP    string
	InsidePort  int
	OutsideIP   string
	OutsidePort int
	DestIP      string
	DestPort    int
}

// ConntrackTable models deterministic SNAT port allocation.
type ConntrackTable struct {
	mu        sync.Mutex
	outsideIP string
	byKey     map[string]NATMapping
	byOutside map[string]NATMapping
}

// NewConntrackTable creates a table translating to outsideIP.
func NewConntrackTable(outsideIP string) *ConntrackTable {
	return &ConntrackTable{outsideIP: outsideIP, byKey: map[string]NATMapping{}, byOutside: map[string]NATMapping{}}
}

func outboundKey(proto, insideIP string, insidePort int, destIP string, destPort int) string {
	return strings.ToLower(proto) + "|" + insideIP + "|" + strconv.Itoa(insidePort) + "|" + destIP + "|" + strconv.Itoa(destPort)
}
func outsideKey(proto string, outsidePort int) string {
	return strings.ToLower(proto) + "|" + strconv.Itoa(outsidePort)
}

func validPort(p int) bool { return p >= 1 && p <= 65535 }
func validIPv4(s string) bool {
	ip := net.ParseIP(s)
	return ip != nil && ip.To4() != nil
}

// TranslateOutbound returns the existing mapping for the tuple, or creates
// one reusing insidePort if free, else allocating the lowest free port >=40000.
func (t *ConntrackTable) TranslateOutbound(proto, insideIP string, insidePort int, destIP string, destPort int) (NATMapping, error) {
	if !validIPv4(insideIP) || !validIPv4(destIP) {
		return NATMapping{}, fmt.Errorf("invalid IPv4 address")
	}
	if !validIPv4(t.outsideIP) {
		return NATMapping{}, fmt.Errorf("invalid outside IP %q", t.outsideIP)
	}
	if !validPort(insidePort) || !validPort(destPort) {
		return NATMapping{}, fmt.Errorf("invalid port")
	}
	if proto == "" {
		return NATMapping{}, fmt.Errorf("empty protocol")
	}
	proto = strings.ToLower(proto)
	t.mu.Lock()
	defer t.mu.Unlock()
	key := outboundKey(proto, insideIP, insidePort, destIP, destPort)
	if m, ok := t.byKey[key]; ok {
		return m, nil
	}
	port := insidePort
	if _, taken := t.byOutside[outsideKey(proto, port)]; taken {
		port = 40000
		for {
			if _, taken := t.byOutside[outsideKey(proto, port)]; !taken {
				break
			}
			port++
			if port > 65535 {
				return NATMapping{}, fmt.Errorf("no free outside port")
			}
		}
	}
	m := NATMapping{Proto: proto, InsideIP: insideIP, InsidePort: insidePort, OutsideIP: t.outsideIP, OutsidePort: port, DestIP: destIP, DestPort: destPort}
	t.byKey[key] = m
	t.byOutside[outsideKey(proto, port)] = m
	return m, nil
}

// TranslateInbound looks up a mapping by protocol and outside port.
func (t *ConntrackTable) TranslateInbound(proto string, outsidePort int) (NATMapping, bool) {
	t.mu.Lock()
	defer t.mu.Unlock()
	m, ok := t.byOutside[outsideKey(proto, outsidePort)]
	return m, ok
}

// Lookup returns the mapping for an outbound tuple without creating one.
func (t *ConntrackTable) Lookup(proto, insideIP string, insidePort int, destIP string, destPort int) (NATMapping, bool) {
	t.mu.Lock()
	defer t.mu.Unlock()
	m, ok := t.byKey[outboundKey(proto, insideIP, insidePort, destIP, destPort)]
	return m, ok
}

// Len returns the number of mappings.
func (t *ConntrackTable) Len() int {
	t.mu.Lock()
	defer t.mu.Unlock()
	return len(t.byKey)
}

// ExpireOutbound removes a mapping, freeing its outside port.
func (t *ConntrackTable) ExpireOutbound(proto, insideIP string, insidePort int, destIP string, destPort int) bool {
	t.mu.Lock()
	defer t.mu.Unlock()
	key := outboundKey(proto, insideIP, insidePort, destIP, destPort)
	m, ok := t.byKey[key]
	if !ok {
		return false
	}
	delete(t.byKey, key)
	delete(t.byOutside, outsideKey(m.Proto, m.OutsidePort))
	return true
}

// --- MTU / fragmentation ---

// NeedsFragmentation reports whether an IPv4 packet exceeds the MTU.
func NeedsFragmentation(packetSize, mtu int) bool {
	return packetSize > mtu && mtu > 0
}

// FragmentCount returns how many IPv4 fragments a packet needs.
// Each fragment carries (mtu-20) rounded down to a multiple of 8 bytes of
// payload (20 = IPv4 header), so FragmentCount(3000,1500)=3.
func FragmentCount(packetSize, mtu int) (int, error) {
	if packetSize <= 0 {
		return 0, fmt.Errorf("invalid packet size %d", packetSize)
	}
	if mtu <= 28 {
		return 0, fmt.Errorf("invalid mtu %d", mtu)
	}
	per := ((mtu - 20) / 8) * 8
	if per <= 0 {
		return 0, fmt.Errorf("invalid mtu %d", mtu)
	}
	return int(math.Ceil(float64(packetSize) / float64(per))), nil
}

// --- ss parser ---

// SocketEntry is one parsed `ss` row.
type SocketEntry struct {
	State     string
	RecvQ     int
	SendQ     int
	LocalAddr string
	LocalPort int
	PeerAddr  string
	PeerPort  int
	Process   string
	PID       int
	FD        int
}

func parseEndpoint(ep string) (string, int, error) {
	idx := strings.LastIndex(ep, ":")
	if idx < 0 {
		return "", 0, fmt.Errorf("bad endpoint %q", ep)
	}
	addr := ep[:idx]
	addr = strings.TrimPrefix(strings.TrimSuffix(addr, "]"), "[")
	if addr == "" {
		addr = "*"
	}
	portStr := ep[idx+1:]
	if portStr == "*" {
		return addr, 0, nil
	}
	p, err := strconv.Atoi(portStr)
	if err != nil {
		return "", 0, fmt.Errorf("bad port %q", portStr)
	}
	return addr, p, nil
}

func parseUsers(rest string) (proc string, pid, fd int) {
	proc = ""
	pid, fd = -1, -1
	start := strings.Index(rest, `"(("`)
	if start < 0 {
		start = strings.Index(rest, "((")
		if start < 0 {
			return
		}
		rest2 := rest[start+2:]
		if end := strings.Index(rest2, ","); end >= 0 {
			proc = strings.Trim(rest2[:end], `"`)
		}
	} else {
		rest2 := rest[start+3:]
		if end := strings.Index(rest2, `"`); end >= 0 {
			proc = rest2[:end]
		}
	}
	if i := strings.Index(rest, "pid="); i >= 0 {
		j := i + 4
		k := j
		for k < len(rest) && rest[k] >= '0' && rest[k] <= '9' {
			k++
		}
		if k > j {
			pid, _ = strconv.Atoi(rest[j:k])
		}
	}
	if i := strings.Index(rest, "fd="); i >= 0 {
		j := i + 3
		k := j
		for k < len(rest) && rest[k] >= '0' && rest[k] <= '9' {
			k++
		}
		if k > j {
			fd, _ = strconv.Atoi(rest[j:k])
		}
	}
	return
}

// ParseSS parses `ss -tanp`-style output.
func ParseSS(text string) ([]SocketEntry, error) {
	var out []SocketEntry
	for ln, raw := range strings.Split(text, "\n") {
		line := strings.TrimSpace(raw)
		if line == "" {
			continue
		}
		fields := strings.Fields(line)
		if len(fields) > 0 && fields[0] == "State" {
			continue
		}
		if len(fields) < 5 {
			return nil, fmt.Errorf("ss line %d: malformed: %q", ln+1, raw)
		}
		recvQ, err1 := strconv.Atoi(fields[1])
		sendQ, err2 := strconv.Atoi(fields[2])
		if err1 != nil || err2 != nil {
			return nil, fmt.Errorf("ss line %d: bad queues: %q", ln+1, raw)
		}
		la, lp, err := parseEndpoint(fields[3])
		if err != nil {
			return nil, fmt.Errorf("ss line %d: %v", ln+1, err)
		}
		pa, pp, err := parseEndpoint(fields[4])
		if err != nil {
			return nil, fmt.Errorf("ss line %d: %v", ln+1, err)
		}
		proc, pid, fd := "", -1, -1
		if len(fields) > 5 {
			proc, pid, fd = parseUsers(strings.Join(fields[5:], " "))
		}
		out = append(out, SocketEntry{State: fields[0], RecvQ: recvQ, SendQ: sendQ, LocalAddr: la, LocalPort: lp, PeerAddr: pa, PeerPort: pp, Process: proc, PID: pid, FD: fd})
	}
	return out, nil
}

// CountByState counts entries per socket state.
func CountByState(entries []SocketEntry) map[string]int {
	m := map[string]int{}
	for _, e := range entries {
		m[e.State]++
	}
	return m
}

// EphemeralUsage counts distinct local ports inside [start,end] and reports
// exhaustion when used >= threshold (threshold<=0 means >=90% of range).
func EphemeralUsage(entries []SocketEntry, start, end, threshold int) (used int, total int, exhausted bool) {
	if end < start {
		return 0, 0, false
	}
	total = end - start + 1
	seen := map[int]bool{}
	for _, e := range entries {
		if e.LocalPort >= start && e.LocalPort <= end {
			seen[e.LocalPort] = true
		}
	}
	used = len(seen)
	if threshold <= 0 {
		threshold = total * 9 / 10
		if threshold < 1 {
			threshold = 1
		}
	}
	return used, total, used >= threshold
}

// --- dig parser ---

// DNSAnswer is one answer-section record.
type DNSAnswer struct {
	Name  string
	TTL   int
	Class string
	Type  string
	Data  string
}

// DigResult is the parsed subset of `dig` output.
type DigResult struct {
	Status      string
	Question    string
	Answers     []DNSAnswer
	QueryTimeMs int
	Server      string
}

// ParseDig parses dig output; it errors if no HEADER status is found.
func ParseDig(text string) (DigResult, error) {
	var res DigResult
	lines := strings.Split(text, "\n")
	inAnswer := false
	inQuestion := false
	for _, raw := range lines {
		line := strings.TrimSpace(raw)
		switch {
		case strings.Contains(line, "HEADER") && strings.Contains(line, "status:"):
			idx := strings.Index(line, "status:")
			rest := strings.TrimSpace(line[idx+len("status:"):])
			res.Status = strings.TrimSuffix(strings.Fields(rest)[0], ",")
		case strings.HasPrefix(line, ";; QUESTION SECTION:"):
			inQuestion = true
		case strings.HasPrefix(line, ";; ANSWER SECTION:"):
			inAnswer = true
			inQuestion = false
		case strings.HasPrefix(line, ";;"):
			if inAnswer || inQuestion {
				inAnswer = false
				inQuestion = false
			}
			if strings.Contains(line, "Query time:") {
				f := strings.Fields(line)
				for i, tok := range f {
					if tok == "time:" && i+1 < len(f) {
						if n, err := strconv.Atoi(f[i+1]); err == nil {
							res.QueryTimeMs = n
						}
					}
				}
			}
			if strings.Contains(line, "SERVER:") {
				idx := strings.Index(line, "SERVER:")
				rest := strings.TrimSpace(line[idx+len("SERVER:"):])
				tok := strings.Fields(rest)[0]
				if h := strings.Index(tok, "#"); h >= 0 {
					tok = tok[:h]
				}
				res.Server = tok
			}
		case line == "":
			inAnswer = false
			inQuestion = false
		case inQuestion && strings.HasPrefix(line, ";"):
			f := strings.Fields(line[1:])
			if len(f) >= 1 {
				res.Question = f[0]
			}
			inQuestion = false
		case inAnswer:
			f := strings.Fields(line)
			if len(f) < 5 {
				return DigResult{}, fmt.Errorf("dig: malformed answer line %q", raw)
			}
			ttl, err := strconv.Atoi(f[1])
			if err != nil {
				return DigResult{}, fmt.Errorf("dig: bad TTL in %q", raw)
			}
			res.Answers = append(res.Answers, DNSAnswer{Name: f[0], TTL: ttl, Class: f[2], Type: f[3], Data: strings.Join(f[4:], " ")})
		}
	}
	if res.Status == "" {
		return DigResult{}, fmt.Errorf("dig: no HEADER status found (malformed dig output)")
	}
	return res, nil
}

func normalizeName(s string) string {
	return strings.ToLower(strings.TrimSuffix(strings.TrimSpace(s), "."))
}

// FollowCNAME follows CNAME records from name, returning the final name and
// the chain of names visited. A cycle returns ErrCNAMELoop.
func FollowCNAME(answers []DNSAnswer, name string) (string, []string, error) {
	byName := map[string]DNSAnswer{}
	for _, a := range answers {
		if strings.EqualFold(a.Type, "CNAME") {
			byName[normalizeName(a.Name)] = a
		}
	}
	cur := normalizeName(name)
	visited := map[string]bool{}
	var chain []string
	for {
		if visited[cur] {
			return "", chain, fmt.Errorf("%w: at %s", ErrCNAMELoop, cur)
		}
		visited[cur] = true
		chain = append(chain, cur)
		rec, ok := byName[cur]
		if !ok {
			return cur, chain, nil
		}
		cur = normalizeName(rec.Data)
		if len(chain) > 32 {
			return "", chain, fmt.Errorf("%w: chain too long", ErrCNAMELoop)
		}
	}
}

// --- tcpdump parser ---

// PacketTrace is one parsed tcpdump line.
type PacketTrace struct {
	Timestamp string
	Proto     string
	SrcIP     string
	SrcPort   int
	DstIP     string
	DstPort   int
	Flags     string
	Seq       int64
	Length    int
}

func splitHostPortDot(ep string) (string, int, error) {
	idx := strings.LastIndex(ep, ".")
	if idx < 0 {
		return "", 0, fmt.Errorf("bad endpoint %q", ep)
	}
	p, err := strconv.Atoi(ep[idx+1:])
	if err != nil {
		return "", 0, fmt.Errorf("bad port in %q", ep)
	}
	return ep[:idx], p, nil
}

// ParseTcpdump parses tcpdump lines. Non-IP banner/blank lines are skipped.
func ParseTcpdump(text string) ([]PacketTrace, error) {
	var out []PacketTrace
	for ln, raw := range strings.Split(text, "\n") {
		line := strings.TrimSpace(raw)
		if line == "" || strings.HasPrefix(line, "tcpdump:") {
			continue
		}
		fields := strings.Fields(line)
		if len(fields) < 2 || fields[1] != "IP" {
			continue // IPv6 / non-IP lines skipped
		}
		if len(fields) < 7 {
			return nil, fmt.Errorf("tcpdump line %d: malformed: %q", ln+1, raw)
		}
		// fields: ts IP src > dst: Flags [..] ...
		arrow := -1
		for i, f := range fields {
			if f == ">" {
				arrow = i
				break
			}
		}
		if arrow < 1 || arrow+1 >= len(fields) {
			return nil, fmt.Errorf("tcpdump line %d: missing '>': %q", ln+1, raw)
		}
		srcIP, srcPort, err := splitHostPortDot(fields[arrow-1])
		if err != nil {
			return nil, fmt.Errorf("tcpdump line %d: %v", ln+1, err)
		}
		dstRaw := strings.TrimSuffix(fields[arrow+1], ":")
		dstIP, dstPort, err := splitHostPortDot(dstRaw)
		if err != nil {
			return nil, fmt.Errorf("tcpdump line %d: %v", ln+1, err)
		}
		pt := PacketTrace{Timestamp: fields[0], Proto: "IP", SrcIP: srcIP, SrcPort: srcPort, DstIP: dstIP, DstPort: dstPort}
		for i, f := range fields {
			if strings.HasPrefix(f, "[") {
				pt.Flags = strings.Trim(f, "[],")
			}
			if f == "length" && i+1 < len(fields) {
				pt.Length, _ = strconv.Atoi(fields[i+1])
			}
			if f == "seq" && i+1 < len(fields) {
				tok := fields[i+1]
				tok = strings.TrimSuffix(tok, ",")
				if c := strings.IndexAny(tok, ":,"); c >= 0 {
					tok = tok[:c]
				}
				pt.Seq, _ = strconv.ParseInt(tok, 10, 64)
			}
		}
		out = append(out, pt)
	}
	return out, nil
}

// --- curl -v parser ---

// CurlTrace is the parsed subset of `curl -v` output.
type CurlTrace struct {
	TLS         bool
	TLSVersion  string
	DNSResolved string
	ConnectedTo string
	HTTPVersion string
	StatusCode  int
	Headers     map[string]string
	SentRequest string
	Evidence    []string
}

// ParseCurlVerbose parses curl -v / --trace-ascii-style starred output.
func ParseCurlVerbose(text string) (CurlTrace, error) {
	ct := CurlTrace{Headers: map[string]string{}}
	seen := false
	for _, raw := range strings.Split(text, "\n") {
		line := raw
		switch {
		case strings.HasPrefix(line, "* "):
			seen = true
			ct.Evidence = append(ct.Evidence, strings.TrimSpace(line))
			body := strings.TrimSpace(line[2:])
			if strings.Contains(body, "Trying ") {
				rest := strings.TrimSpace(strings.TrimPrefix(body, "Trying "))
				rest = strings.TrimPrefix(rest, "Trying ")
				// "*   Trying 1.2.3.4:443..."
				f := strings.Fields(body)
				for _, tok := range f {
					if strings.Contains(tok, ":") && net.ParseIP(strings.Split(tok, ":")[0]) != nil {
						ct.DNSResolved = strings.Split(tok, ":")[0]
					}
				}
				_ = rest
			}
			if strings.Contains(body, "Connected to") {
				f := strings.Fields(body)
				// Connected to host (ip) port N
				for i, tok := range f {
					if tok == "to" && i+1 < len(f) {
						ct.ConnectedTo = f[i+1]
					}
					if strings.HasPrefix(tok, "(") && strings.HasSuffix(tok, ")") {
						ip := tok[1 : len(tok)-1]
						if net.ParseIP(ip) != nil {
							ct.DNSResolved = ip
							if ct.ConnectedTo == "" {
								ct.ConnectedTo = ip
							}
						}
					}
				}
			}
			if strings.Contains(body, "SSL connection") || strings.Contains(body, "TLS") {
				ct.TLS = true
				f := strings.Fields(body)
				for _, tok := range f {
					tok = strings.Trim(tok, ":/")
					if strings.HasPrefix(tok, "TLS") || strings.HasPrefix(tok, "SSL") {
						ct.TLSVersion = tok
					}
				}
			}
			if strings.Contains(body, "Hostname was found in DNS cache") || strings.Contains(body, "resolve") {
				// keep DNSResolved if already extracted from Trying/Connected
			}
		case strings.HasPrefix(line, "> "):
			seen = true
			body := strings.TrimSpace(line[2:])
			if ct.SentRequest == "" && body != "" {
				ct.SentRequest = body
			}
			if k, v, ok := strings.Cut(body, ":"); ok && !strings.Contains(body, "HTTP/") {
				ct.Headers[strings.ToLower(k)] = strings.TrimSpace(v)
			}
		case strings.HasPrefix(line, "< "):
			seen = true
			body := strings.TrimSpace(line[2:])
			f := strings.Fields(body)
			if len(f) >= 3 && strings.HasPrefix(f[0], "HTTP/") {
				ct.HTTPVersion = f[0]
				if n, err := strconv.Atoi(f[1]); err == nil {
					ct.StatusCode = n
				}
			} else if k, v, ok := strings.Cut(body, ":"); ok {
				ct.Headers[strings.ToLower(strings.TrimSpace(k))] = strings.TrimSpace(v)
			}
		}
	}
	if !seen {
		return CurlTrace{}, fmt.Errorf("curl: no verbose trace lines found (malformed curl -v output)")
	}
	return ct, nil
}

// --- Diagnoser ---

// Diagnosis is the verdict for one failure.
type Diagnosis struct {
	Layer    string
	Reason   string
	Evidence string
	Severity string
}

// EvidenceLine returns the first line of text containing substr, or "".
func EvidenceLine(text, substr string) string {
	for _, line := range strings.Split(text, "\n") {
		if strings.Contains(line, substr) {
			return strings.TrimSpace(line)
		}
	}
	return ""
}

func firstLineContaining(text string, subs []string) string {
	for _, line := range strings.Split(text, "\n") {
		for _, s := range subs {
			if strings.Contains(line, s) {
				return strings.TrimSpace(line)
			}
		}
	}
	return ""
}

// DiagnoseExhaustion reports socket exhaustion from parsed ss entries.
func DiagnoseExhaustion(entries []SocketEntry) Diagnosis {
	counts := CountByState(entries)
	total := len(entries)
	if total == 0 {
		return Diagnosis{Layer: "none", Reason: "no sockets observed", Severity: "ok"}
	}
	for _, state := range []string{"TIME_WAIT", "CLOSE_WAIT"} {
		n := counts[state]
		if n >= 10 && n*2 >= total {
			ev := state
			return Diagnosis{Layer: "socket-exhaustion", Reason: fmt.Sprintf("%s buildup (%d of %d sockets): TIME_WAIT/ephemeral-port exhaustion risk", state, n, total), Evidence: ev, Severity: "critical"}
		}
	}
	return Diagnosis{Layer: "none", Reason: "no socket exhaustion evidence", Severity: "ok"}
}

// Diagnose localizes a failure from combined terminal evidence.
// Priority: CNAME loop / DNS status / unresolvable host (dns) > TLS errors
// (tls) > address-in-use (socket-exhaustion) > TIME_WAIT/CLOSE_WAIT buildup
// (socket-exhaustion) > fragmentation/unreachable (routing) > connect errors
// (reachability) > HTTP status >=400 (http) > healthy (none) > inconclusive.
func Diagnose(ssOut, digOut, tcpdumpOut, curlOut string) Diagnosis {
	// DNS layer
	if digOut != "" {
		if res, err := ParseDig(digOut); err == nil {
			if _, _, err := FollowCNAME(res.Answers, res.Question); err != nil && errors.Is(err, ErrCNAMELoop) {
				return Diagnosis{Layer: "dns", Reason: err.Error(), Evidence: firstLineContaining(digOut, []string{"CNAME"}), Severity: "critical"}
			}
			// Also check any answer name for a loop
			for _, a := range res.Answers {
				if _, _, err := FollowCNAME(res.Answers, a.Name); err != nil && errors.Is(err, ErrCNAMELoop) {
					return Diagnosis{Layer: "dns", Reason: err.Error(), Evidence: firstLineContaining(digOut, []string{"CNAME"}), Severity: "critical"}
				}
			}
			if res.Status != "" && res.Status != "NOERROR" {
				return Diagnosis{Layer: "dns", Reason: fmt.Sprintf("DNS status %s", res.Status), Evidence: EvidenceLine(digOut, "status:"), Severity: "critical"}
			}
		}
	}
	if ev := firstLineContaining(curlOut, []string{"Could not resolve host", "Name or service not known", "Could not resolve:"}); ev != "" {
		return Diagnosis{Layer: "dns", Reason: "curl could not resolve host", Evidence: ev, Severity: "critical"}
	}
	// TLS layer
	if ev := firstLineContaining(curlOut, []string{"SSL certificate problem", "certificate has expired", "unable to get local issuer", "handshake failure", "SSL handshake", "alert handshake", "certificate verify failed"}); ev != "" {
		return Diagnosis{Layer: "tls", Reason: "TLS handshake/certificate failure", Evidence: ev, Severity: "critical"}
	}
	// Socket exhaustion (curl explicit)
	if ev := firstLineContaining(curlOut, []string{"Cannot assign requested address", "Address already in use", "address already in use"}); ev != "" {
		return Diagnosis{Layer: "socket-exhaustion", Reason: "ephemeral port / address exhaustion", Evidence: ev, Severity: "critical"}
	}
	// Socket exhaustion (ss buildup)
	if ssOut != "" {
		if entries, err := ParseSS(ssOut); err == nil && len(entries) > 0 {
			d := DiagnoseExhaustion(entries)
			if d.Layer == "socket-exhaustion" {
				d.Evidence = firstLineContaining(ssOut, []string{"TIME_WAIT", "CLOSE_WAIT"})
				return d
			}
		}
	}
	// Routing layer
	if ev := firstLineContaining(tcpdumpOut, []string{"fragmentation needed", "dest unreachable", "destination unreachable", "network unreachable", "can't fragment", "need to frag"}); ev != "" {
		return Diagnosis{Layer: "routing", Reason: "routing/MTU fragmentation failure", Evidence: ev, Severity: "warning"}
	}
	if ev := firstLineContaining(curlOut, []string{"network unreachable", "No route to host"}); ev != "" {
		return Diagnosis{Layer: "routing", Reason: "no route to host", Evidence: ev, Severity: "warning"}
	}
	// Reachability
	if ev := firstLineContaining(curlOut, []string{"Connection refused", "Failed to connect", "Connection timed out", "Operation timed out", "Connection reset"}); ev != "" {
		return Diagnosis{Layer: "reachability", Reason: "connection failed (refused/timeout/reset)", Evidence: ev, Severity: "critical"}
	}
	// HTTP layer / healthy
	if ct, err := ParseCurlVerbose(curlOut); err == nil && ct.StatusCode != 0 {
		ev := firstLineContaining(curlOut, []string{"< HTTP/"})
		if ct.StatusCode >= 500 {
			return Diagnosis{Layer: "http", Reason: fmt.Sprintf("HTTP %d server error", ct.StatusCode), Evidence: ev, Severity: "critical"}
		}
		if ct.StatusCode >= 400 {
			return Diagnosis{Layer: "http", Reason: fmt.Sprintf("HTTP %d client error", ct.StatusCode), Evidence: ev, Severity: "warning"}
		}
		return Diagnosis{Layer: "none", Reason: fmt.Sprintf("healthy HTTP %d", ct.StatusCode), Evidence: ev, Severity: "ok"}
	}
	if digOut != "" {
		if res, err := ParseDig(digOut); err == nil && res.Status == "NOERROR" && len(res.Answers) > 0 {
			return Diagnosis{Layer: "none", Reason: "DNS resolved and no failure evidence", Evidence: EvidenceLine(digOut, "status:"), Severity: "ok"}
		}
	}
	return Diagnosis{Layer: "reachability", Reason: "inconclusive: insufficient evidence", Severity: "warning"}
}

// SortedKeys helper (used by tests/diagnostics for deterministic output).
func SortedKeys(m map[string]int) []string {
	keys := make([]string, 0, len(m))
	for k := range m {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	return keys
}
