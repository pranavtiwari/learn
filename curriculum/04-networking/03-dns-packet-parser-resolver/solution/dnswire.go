package dnswire

import (
	"bytes"
	"encoding/binary"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net"
	"strings"
	"sync"
	"time"
)

// ErrNotImplemented is returned by unimplemented starter methods.
var ErrNotImplemented = errors.New("TODO: not implemented")

// DNS record types and classes used by this lesson.
const (
	TypeA     = 1
	TypeCNAME = 5
	TypeTXT   = 16
	TypeAAAA  = 28
	ClassIN   = 1
)

var (
	// ErrTruncated reports a packet that ends before a promised field.
	ErrTruncated = errors.New("dns: truncated message")
	// ErrBadPointer reports a compression pointer that loops or points
	// outside the message.
	ErrBadPointer = errors.New("dns: bad compression pointer")
	// ErrBadName reports an invalid domain name (bad label length,
	// empty label, or encoded name over 255 bytes).
	ErrBadName = errors.New("dns: bad name")
)

// Header is the 12-byte DNS message header. Counts are uint16;
// EncodeMessage derives them from slice lengths, ParseMessage fills
// them from the wire.
type Header struct {
	ID      uint16
	Flags   uint16
	QDCount uint16
	ANCount uint16
	NSCount uint16
	ARCount uint16
}

// QR reports the response bit (Flags bit 15).
func (h Header) QR() bool { return h.Flags&0x8000 != 0 }

// Opcode extracts the 4-bit opcode (Flags bits 14..11).
func (h Header) Opcode() uint8 { return uint8((h.Flags >> 11) & 0xF) }

// TC reports the truncation bit (Flags bit 9).
func (h Header) TC() bool { return h.Flags&0x0200 != 0 }

// RCODE extracts the 4-bit response code (Flags bits 3..0).
func (h Header) RCODE() uint8 { return uint8(h.Flags & 0xF) }

// RD reports the recursion-desired bit (Flags bit 8).
func (h Header) RD() bool { return h.Flags&0x0100 != 0 }

// Question is one entry in the question section.
type Question struct {
	Name  string
	Type  uint16
	Class uint16
}

// Record is one resource record. Data's representation depends on Type:
// A/AAAA hold dotted-quoted IP text, CNAME holds a target name, TXT
// holds the concatenated character-strings, and unknown types hold the
// hex-encoded RDATA.
type Record struct {
	Name  string
	Type  uint16
	Class uint16
	TTL   uint32
	Data  string
}

// Message is a parsed or to-be-encoded DNS packet.
type Message struct {
	Header      Header
	Questions   []Question
	Answers     []Record
	Authorities []Record
	Additionals []Record
}

// maxPointerJumps bounds compression-pointer chains so a crafted loop
// terminates with ErrBadPointer instead of spinning forever.
const maxPointerJumps = 128

// parseName decodes the (possibly compressed) name at offset in data.
// It returns the dotted name ("." for the root) and the offset just
// after the name in the original stream: after the terminating zero, or
// after the first pointer's two bytes if a pointer was followed.
func parseName(data []byte, offset int) (string, int, error) {
	if offset < 0 || offset >= len(data) {
		return "", 0, ErrTruncated
	}
	var labels []string
	next := -1
	pos := offset
	wireLen := 0
	jumps := 0
	visited := make(map[int]bool)
	for {
		if pos < 0 || pos >= len(data) {
			return "", 0, ErrTruncated
		}
		b := data[pos]
		switch {
		case b == 0:
			if next == -1 {
				next = pos + 1
			}
			wireLen++
			if wireLen > 255 {
				return "", 0, ErrBadName
			}
			if len(labels) == 0 {
				return ".", next, nil
			}
			return strings.Join(labels, "."), next, nil
		case b&0xC0 == 0xC0:
			if pos+1 >= len(data) {
				return "", 0, ErrTruncated
			}
			ptr := int(binary.BigEndian.Uint16(data[pos:pos+2]) & 0x3FFF)
			if ptr >= len(data) {
				return "", 0, fmt.Errorf("%w: offset %d", ErrBadPointer, ptr)
			}
			if next == -1 {
				next = pos + 2
			}
			jumps++
			if jumps > maxPointerJumps || visited[ptr] {
				return "", 0, ErrBadPointer
			}
			visited[ptr] = true
			pos = ptr
		case b&0xC0 != 0:
			// 01/10 top bits are reserved: not a label, not a pointer.
			return "", 0, ErrBadName
		default:
			// b is a label length in 1..63.
			if pos+1+int(b) > len(data) {
				return "", 0, ErrTruncated
			}
			labels = append(labels, string(data[pos+1:pos+1+int(b)]))
			wireLen += 1 + int(b)
			if wireLen > 255 {
				return "", 0, ErrBadName
			}
			pos += 1 + int(b)
		}
	}
}

// ParseMessage decodes a complete DNS wire packet. Bounds failures
// return ErrTruncated, compression problems ErrBadPointer, and
// malformed labels ErrBadName (all errors.Is-compatible).
func ParseMessage(data []byte) (*Message, error) {
	if len(data) < 12 {
		return nil, ErrTruncated
	}
	msg := &Message{}
	msg.Header.ID = binary.BigEndian.Uint16(data[0:2])
	msg.Header.Flags = binary.BigEndian.Uint16(data[2:4])
	msg.Header.QDCount = binary.BigEndian.Uint16(data[4:6])
	msg.Header.ANCount = binary.BigEndian.Uint16(data[6:8])
	msg.Header.NSCount = binary.BigEndian.Uint16(data[8:10])
	msg.Header.ARCount = binary.BigEndian.Uint16(data[10:12])

	off := 12
	for i := 0; i < int(msg.Header.QDCount); i++ {
		name, next, err := parseName(data, off)
		if err != nil {
			return nil, err
		}
		if next+4 > len(data) {
			return nil, ErrTruncated
		}
		q := Question{
			Name:  name,
			Type:  binary.BigEndian.Uint16(data[next : next+2]),
			Class: binary.BigEndian.Uint16(data[next+2 : next+4]),
		}
		msg.Questions = append(msg.Questions, q)
		off = next + 4
	}

	parseSection := func(count uint16) ([]Record, error) {
		var records []Record
		for i := 0; i < int(count); i++ {
			name, next, err := parseName(data, off)
			if err != nil {
				return nil, err
			}
			if next+10 > len(data) {
				return nil, ErrTruncated
			}
			rec := Record{
				Name:  name,
				Type:  binary.BigEndian.Uint16(data[next : next+2]),
				Class: binary.BigEndian.Uint16(data[next+2 : next+4]),
				TTL:   binary.BigEndian.Uint32(data[next+4 : next+8]),
			}
			rdlen := int(binary.BigEndian.Uint16(data[next+8 : next+10]))
			rdataStart := next + 10
			rdataEnd := rdataStart + rdlen
			if rdataEnd > len(data) {
				return nil, ErrTruncated
			}
			rdata := data[rdataStart:rdataEnd]
			switch rec.Type {
			case TypeA:
				if rdlen == 4 {
					rec.Data = net.IP(rdata).String()
				} else {
					rec.Data = hex.EncodeToString(rdata)
				}
			case TypeAAAA:
				if rdlen == 16 {
					rec.Data = net.IP(rdata).String()
				} else {
					rec.Data = hex.EncodeToString(rdata)
				}
			case TypeCNAME:
				target, _, err := parseName(data, rdataStart)
				if err != nil {
					return nil, err
				}
				rec.Data = target
			case TypeTXT:
				var sb strings.Builder
				for p := rdataStart; p < rdataEnd; {
					l := int(data[p])
					p++
					if p+l > rdataEnd {
						return nil, ErrTruncated
					}
					sb.Write(data[p : p+l])
					p += l
				}
				rec.Data = sb.String()
			default:
				rec.Data = hex.EncodeToString(rdata)
			}
			records = append(records, rec)
			off = rdataEnd
		}
		return records, nil
	}

	var err error
	if msg.Answers, err = parseSection(msg.Header.ANCount); err != nil {
		return nil, err
	}
	if msg.Authorities, err = parseSection(msg.Header.NSCount); err != nil {
		return nil, err
	}
	if msg.Additionals, err = parseSection(msg.Header.ARCount); err != nil {
		return nil, err
	}
	return msg, nil
}

// encodeName writes name uncompressed. Each label must be 1..63 bytes
// and the total wire length at most 255 bytes.
func encodeName(buf *bytes.Buffer, name string) error {
	if name == "." {
		buf.WriteByte(0)
		return nil
	}
	trimmed := strings.TrimSuffix(name, ".")
	if trimmed == "" {
		return ErrBadName
	}
	labels := strings.Split(trimmed, ".")
	total := 1 // terminating zero
	for _, l := range labels {
		if len(l) == 0 || len(l) > 63 {
			return fmt.Errorf("%w: bad label %q", ErrBadName, l)
		}
		total += 1 + len(l)
	}
	if total > 255 {
		return ErrBadName
	}
	for _, l := range labels {
		buf.WriteByte(byte(len(l)))
		buf.WriteString(l)
	}
	buf.WriteByte(0)
	return nil
}

func putU16(buf *bytes.Buffer, v uint16) {
	var b [2]byte
	binary.BigEndian.PutUint16(b[:], v)
	buf.Write(b[:])
}

func putU32(buf *bytes.Buffer, v uint32) {
	var b [4]byte
	binary.BigEndian.PutUint32(b[:], v)
	buf.Write(b[:])
}

// encodeRDATA renders a record's Data field per its type.
func encodeRDATA(rec Record) ([]byte, error) {
	switch rec.Type {
	case TypeA:
		ip := net.ParseIP(rec.Data)
		if ip == nil || ip.To4() == nil {
			return nil, fmt.Errorf("%w: invalid A address %q", ErrBadName, rec.Data)
		}
		return ip.To4(), nil
	case TypeAAAA:
		ip := net.ParseIP(rec.Data)
		if ip == nil {
			return nil, fmt.Errorf("%w: invalid AAAA address %q", ErrBadName, rec.Data)
		}
		return ip.To16(), nil
	case TypeCNAME:
		var buf bytes.Buffer
		if err := encodeName(&buf, rec.Data); err != nil {
			return nil, err
		}
		return buf.Bytes(), nil
	case TypeTXT:
		var buf bytes.Buffer
		if rec.Data == "" {
			buf.WriteByte(0)
			return buf.Bytes(), nil
		}
		rest := rec.Data
		for len(rest) > 0 {
			chunk := rest
			if len(chunk) > 255 {
				chunk = chunk[:255]
			}
			buf.WriteByte(byte(len(chunk)))
			buf.WriteString(chunk)
			rest = rest[len(chunk):]
		}
		return buf.Bytes(), nil
	default:
		b, err := hex.DecodeString(rec.Data)
		if err != nil {
			return nil, fmt.Errorf("%w: invalid hex rdata %q", ErrBadName, rec.Data)
		}
		return b, nil
	}
}

func encodeRecord(buf *bytes.Buffer, rec Record) error {
	if err := encodeName(buf, rec.Name); err != nil {
		return err
	}
	rdata, err := encodeRDATA(rec)
	if err != nil {
		return err
	}
	putU16(buf, rec.Type)
	putU16(buf, rec.Class)
	putU32(buf, rec.TTL)
	putU16(buf, uint16(len(rdata)))
	buf.Write(rdata)
	return nil
}

// EncodeMessage serializes msg uncompressed. Header counts are derived
// from the slice lengths; ID and Flags come from msg.Header.
func EncodeMessage(msg *Message) ([]byte, error) {
	if msg == nil {
		return nil, ErrBadName
	}
	var buf bytes.Buffer
	putU16(&buf, msg.Header.ID)
	putU16(&buf, msg.Header.Flags)
	putU16(&buf, uint16(len(msg.Questions)))
	putU16(&buf, uint16(len(msg.Answers)))
	putU16(&buf, uint16(len(msg.Authorities)))
	putU16(&buf, uint16(len(msg.Additionals)))
	for _, q := range msg.Questions {
		if err := encodeName(&buf, q.Name); err != nil {
			return nil, err
		}
		putU16(&buf, q.Type)
		putU16(&buf, q.Class)
	}
	for _, section := range [][]Record{msg.Answers, msg.Authorities, msg.Additionals} {
		for _, rec := range section {
			if err := encodeRecord(&buf, rec); err != nil {
				return nil, err
			}
		}
	}
	return buf.Bytes(), nil
}

// BuildQuery builds a standard query packet with RD set and one
// question with class IN.
func BuildQuery(id uint16, name string, qtype uint16) ([]byte, error) {
	msg := &Message{
		Header:    Header{ID: id, Flags: 0x0100, QDCount: 1},
		Questions: []Question{{Name: name, Type: qtype, Class: ClassIN}},
	}
	return EncodeMessage(msg)
}

// cacheKey identifies a cached answer set. Name is lower-cased because
// DNS names are case-insensitive.
type cacheKey struct {
	name  string
	qtype uint16
}

type cacheEntry struct {
	records []Record
	expires time.Time
}

// Cache is a mutex-guarded TTL cache keyed by (name, qtype).
type Cache struct {
	mu      sync.Mutex
	entries map[cacheKey]cacheEntry
}

// NewCache returns an empty Cache.
func NewCache() *Cache {
	return &Cache{entries: make(map[cacheKey]cacheEntry)}
}

func cacheKeyFor(name string, qtype uint16) cacheKey {
	return cacheKey{name: strings.ToLower(name), qtype: qtype}
}

// Get returns the cached records for (name, qtype) if present and not
// expired at now. Expired entries are evicted.
func (c *Cache) Get(name string, qtype uint16, now time.Time) ([]Record, bool) {
	if c == nil {
		return nil, false
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	key := cacheKeyFor(name, qtype)
	entry, ok := c.entries[key]
	if !ok {
		return nil, false
	}
	if !now.Before(entry.expires) {
		delete(c.entries, key)
		return nil, false
	}
	out := make([]Record, len(entry.records))
	copy(out, entry.records)
	return out, true
}

// Set stores records expiring at now plus the minimum TTL among them.
// Empty record sets and sets whose minimum TTL is 0 store nothing.
func (c *Cache) Set(name string, qtype uint16, records []Record, now time.Time) {
	if c == nil || len(records) == 0 {
		return
	}
	minTTL := records[0].TTL
	for _, r := range records[1:] {
		if r.TTL < minTTL {
			minTTL = r.TTL
		}
	}
	if minTTL == 0 {
		return
	}
	stored := make([]Record, len(records))
	copy(stored, records)
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.entries == nil {
		c.entries = make(map[cacheKey]cacheEntry)
	}
	c.entries[cacheKeyFor(name, qtype)] = cacheEntry{
		records: stored,
		expires: now.Add(time.Duration(minTTL) * time.Second),
	}
}

// Len returns the number of entries currently stored (expired entries
// are removed lazily by Get).
func (c *Cache) Len() int {
	if c == nil {
		return 0
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	return len(c.entries)
}

// Resolver is a stub DNS client speaking UDP to Addr, with TCP
// fallback on truncation, optional caching, and a per-query timeout.
type Resolver struct {
	Addr    string
	Cache   *Cache
	Timeout time.Duration

	mu     sync.Mutex
	nextID uint16
}

// nextQueryID returns the next deterministic query ID, starting at 1.
func (r *Resolver) nextQueryID() uint16 {
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.nextID == 0 {
		r.nextID = 1
	}
	id := r.nextID
	r.nextID++
	return id
}

// Lookup resolves name/qtype, consulting the cache first when one is
// configured. On a cache miss it sends a UDP query; a TC-bit response
// retries the same query over TCP. A non-zero RCODE is an error.
func (r *Resolver) Lookup(name string, qtype uint16) ([]Record, error) {
	if r.Cache != nil {
		if records, ok := r.Cache.Get(name, qtype, time.Now()); ok {
			return records, nil
		}
	}
	timeout := r.Timeout
	if timeout <= 0 {
		timeout = 2 * time.Second
	}
	query, err := BuildQuery(r.nextQueryID(), name, qtype)
	if err != nil {
		return nil, err
	}

	msg, err := r.lookupUDP(query, timeout)
	if err != nil {
		return nil, err
	}
	if msg.Header.TC() {
		msg, err = r.lookupTCP(query, timeout)
		if err != nil {
			return nil, err
		}
	}
	if msg.Header.RCODE() != 0 {
		return nil, fmt.Errorf("dns: server returned rcode %d", msg.Header.RCODE())
	}
	if r.Cache != nil {
		r.Cache.Set(name, qtype, msg.Answers, time.Now())
	}
	return msg.Answers, nil
}

func (r *Resolver) lookupUDP(query []byte, timeout time.Duration) (*Message, error) {
	conn, err := net.DialTimeout("udp", r.Addr, timeout)
	if err != nil {
		return nil, err
	}
	defer conn.Close()
	if err := conn.SetDeadline(time.Now().Add(timeout)); err != nil {
		return nil, err
	}
	if _, err := conn.Write(query); err != nil {
		return nil, err
	}
	buf := make([]byte, 65535)
	n, err := conn.Read(buf)
	if err != nil {
		return nil, err
	}
	return ParseMessage(buf[:n])
}

func (r *Resolver) lookupTCP(query []byte, timeout time.Duration) (*Message, error) {
	conn, err := net.DialTimeout("tcp", r.Addr, timeout)
	if err != nil {
		return nil, err
	}
	defer conn.Close()
	if err := conn.SetDeadline(time.Now().Add(timeout)); err != nil {
		return nil, err
	}
	if len(query) > 0xFFFF {
		return nil, fmt.Errorf("dns: query too large: %d bytes", len(query))
	}
	var lenBuf [2]byte
	binary.BigEndian.PutUint16(lenBuf[:], uint16(len(query)))
	if _, err := conn.Write(append(lenBuf[:], query...)); err != nil {
		return nil, err
	}
	var respLen [2]byte
	if _, err := io.ReadFull(conn, respLen[:]); err != nil {
		return nil, err
	}
	buf := make([]byte, int(binary.BigEndian.Uint16(respLen[:])))
	if _, err := io.ReadFull(conn, buf); err != nil {
		return nil, err
	}
	return ParseMessage(buf)
}
