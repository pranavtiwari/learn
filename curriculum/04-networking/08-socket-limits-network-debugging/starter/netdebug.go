package netdebug

import (
	"errors"
	"net"
)

var errNotImplemented = errors.New("TODO: not implemented")

var ErrCNAMELoop = errors.New("CNAME loop detected")

type CIDR struct {
	IP        net.IP
	Network   net.IP
	PrefixLen int
	Mask      net.IPMask
}

func ParseCIDR(s string) (CIDR, error)                      { return CIDR{}, errNotImplemented }
func (c CIDR) NetworkAddress() net.IP                       { return nil }
func (c CIDR) BroadcastAddress() net.IP                     { return nil }
func (c CIDR) FirstUsable() net.IP                          { return nil }
func (c CIDR) LastUsable() net.IP                           { return nil }
func (c CIDR) Contains(ipStr string) bool                   { return false }
func (c CIDR) NumAddresses() uint64                         { return 0 }
func (c CIDR) UsableHosts() uint64                          { return 0 }

type NATMapping struct {
	Proto       string
	InsideIP    string
	InsidePort  int
	OutsideIP   string
	OutsidePort int
	DestIP      string
	DestPort    int
}

type ConntrackTable struct{}

func NewConntrackTable(outsideIP string) *ConntrackTable { return &ConntrackTable{} }
func (t *ConntrackTable) TranslateOutbound(proto, insideIP string, insidePort int, destIP string, destPort int) (NATMapping, error) {
	return NATMapping{}, errNotImplemented
}
func (t *ConntrackTable) TranslateInbound(proto string, outsidePort int) (NATMapping, bool) {
	return NATMapping{}, false
}
func (t *ConntrackTable) Lookup(proto, insideIP string, insidePort int, destIP string, destPort int) (NATMapping, bool) {
	return NATMapping{}, false
}
func (t *ConntrackTable) Len() int { return 0 }
func (t *ConntrackTable) ExpireOutbound(proto, insideIP string, insidePort int, destIP string, destPort int) bool {
	return false
}

func NeedsFragmentation(packetSize, mtu int) bool { return false }
func FragmentCount(packetSize, mtu int) (int, error) {
	return 0, errNotImplemented
}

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

func ParseSS(text string) ([]SocketEntry, error) { return nil, errNotImplemented }
func CountByState(entries []SocketEntry) map[string]int {
	return map[string]int{}
}
func EphemeralUsage(entries []SocketEntry, start, end, threshold int) (int, int, bool) {
	return 0, 0, false
}

type DNSAnswer struct {
	Name  string
	TTL   int
	Class string
	Type  string
	Data  string
}

type DigResult struct {
	Status      string
	Question    string
	Answers     []DNSAnswer
	QueryTimeMs int
	Server      string
}

func ParseDig(text string) (DigResult, error) { return DigResult{}, errNotImplemented }
func FollowCNAME(answers []DNSAnswer, name string) (string, []string, error) {
	return "", nil, errNotImplemented
}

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

func ParseTcpdump(text string) ([]PacketTrace, error) { return nil, errNotImplemented }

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

func ParseCurlVerbose(text string) (CurlTrace, error) { return CurlTrace{}, errNotImplemented }

type Diagnosis struct {
	Layer    string
	Reason   string
	Evidence string
	Severity string
}

func EvidenceLine(text, substr string) string { return "" }
func DiagnoseExhaustion(entries []SocketEntry) Diagnosis {
	return Diagnosis{}
}
func Diagnose(ssOut, digOut, tcpdumpOut, curlOut string) Diagnosis { return Diagnosis{} }
func SortedKeys(m map[string]int) []string                         { return nil }
