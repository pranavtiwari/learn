package eventlog

import (
	"bufio"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"hash/crc32"
	"hash/fnv"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
)

var (
	ErrNotImplemented   = errors.New("TODO: not implemented")
	ErrInvalidInput     = errors.New("invalid input")
	ErrTopicExists      = errors.New("topic already exists")
	ErrTopicNotFound    = errors.New("topic not found")
	ErrInvalidPartition = errors.New("invalid partition")
	ErrOffsetOutOfRange = errors.New("offset out of range")
	ErrGroupNotFound    = errors.New("consumer group not found")
	ErrMemberNotFound   = errors.New("member not found")
	ErrClosed           = errors.New("broker closed")
)

type Record struct {
	Topic     string
	Partition int
	Offset    int64
	Key       string
	Value     []byte
	Timestamp int64
}

type topicState struct {
	name       string
	partitions int
	rr         uint64 // round-robin counter for empty keys
	// per partition: segment files in order, each segment is a file path
	segments [][]string // [partition][segmentIndex]path -- simplified: one segment list per partition
	segSizes []int64    // per partition current segment size
	ends     []int64    // per partition next offset
}

type groupState struct {
	name      string
	topic     string
	members   map[string]bool
	committed map[int]int64 // partition -> next offset to consume
	fetch     map[string]map[int]int64
}

type Broker struct {
	mu         sync.Mutex
	dir        string
	segmentMax int64
	topics     map[string]*topicState
	groups     map[string]*groupState
	closed     bool
	clock      int64
	files      map[string]*os.File // open append handles by path
}

func NewBroker(dir string, segmentMaxBytes int) (*Broker, error) {
	_ = dir
	_ = segmentMaxBytes
	return nil, ErrNotImplemented
}

func countRecords(path string) (int64, error) {
	f, err := os.Open(path)
	if err != nil {
		return 0, err
	}
	defer f.Close()
	r := bufio.NewReader(f)
	var n int64
	for {
		var hdr [4]byte
		if _, err := io.ReadFull(r, hdr[:]); err != nil {
			break
		}
		l := binary.BigEndian.Uint32(hdr[:])
		if l > 1<<28 {
			break
		}
		var cb [4]byte
		if _, err := io.ReadFull(r, cb[:]); err != nil {
			break
		}
		buf := make([]byte, l)
		if _, err := io.ReadFull(r, buf); err != nil {
			break
		}
		n++
	}
	return n, nil
}

type storedRecord struct {
	Key string `json:"k"`
	Val []byte `json:"v"`
	Ts  int64  `json:"ts"`
}

func encodeRecordFrame(rec storedRecord) ([]byte, error) {
	payload, err := json.Marshal(rec)
	if err != nil {
		return nil, err
	}
	var out []byte
	var lb [4]byte
	binary.BigEndian.PutUint32(lb[:], uint32(len(payload)))
	out = append(out, lb[:]...)
	var cb [4]byte
	binary.BigEndian.PutUint32(cb[:], crc32.ChecksumIEEE(payload))
	out = append(out, cb[:]...)
	out = append(out, payload...)
	return out, nil
}

func (b *Broker) openAppend(path string) (*os.File, error) {
	if f, ok := b.files[path]; ok {
		return f, nil
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return nil, err
	}
	f, err := os.OpenFile(path, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o644)
	if err != nil {
		return nil, err
	}
	b.files[path] = f
	return f, nil
}

// exported field names for JSON in groupState need export; we handle via custom: groupState fields are unexported, json won't persist.
// So persist a DTO instead.
type groupDTO struct {
	Name      string           `json:"name"`
	Topic     string           `json:"topic"`
	Members   []string         `json:"members"`
	Committed map[string]int64 `json:"committed"` // partition as string
}

func (b *Broker) saveGroups() error {
	dtos := map[string]groupDTO{}
	for name, g := range b.groups {
		members := []string{}
		for m := range g.members {
			members = append(members, m)
		}
		sort.Strings(members)
		comm := map[string]int64{}
		for p, o := range g.committed {
			comm[fmt.Sprintf("%d", p)] = o
		}
		dtos[name] = groupDTO{Name: g.name, Topic: g.topic, Members: members, Committed: comm}
	}
	data, err := json.Marshal(dtos)
	if err != nil {
		return err
	}
	tmp := filepath.Join(b.dir, "groups.json.tmp")
	if err := os.WriteFile(tmp, data, 0o644); err != nil {
		return err
	}
	return os.Rename(tmp, filepath.Join(b.dir, "groups.json"))
}

func (b *Broker) checkOpen() error {
	if b.closed {
		return ErrClosed
	}
	return nil
}

func hashKey(key string) uint64 {
	h := fnv.New64a()
	h.Write([]byte(key))
	return h.Sum64()
}

func (b *Broker) CreateTopic(name string, partitions int) error {
	_ = b
	_ = name
	_ = partitions
	_ = strings.ContainsAny
	return ErrNotImplemented
}

func (b *Broker) Append(topic, key string, value []byte) (int, int64, error) {
	_ = b
	_ = topic
	_ = key
	_ = value
	return 0, 0, ErrNotImplemented
}

func (b *Broker) readPartition(topic string, part int) ([]Record, error) {
	ts := b.topics[topic]
	var out []Record
	var offset int64
	for _, seg := range ts.segments[part] {
		f, err := os.Open(seg)
		if err != nil {
			continue
		}
		r := bufio.NewReader(f)
		for {
			var lb [4]byte
			if _, err := io.ReadFull(r, lb[:]); err != nil {
				break
			}
			l := binary.BigEndian.Uint32(lb[:])
			var cb [4]byte
			if _, err := io.ReadFull(r, cb[:]); err != nil {
				break
			}
			if l > 1<<28 {
				break
			}
			payload := make([]byte, l)
			if _, err := io.ReadFull(r, payload); err != nil {
				break
			}
			if crc32.ChecksumIEEE(payload) != binary.BigEndian.Uint32(cb[:]) {
				f.Close()
				return nil, fmt.Errorf("%w: crc mismatch in segment", ErrOffsetOutOfRange)
			}
			var sr storedRecord
			if err := json.Unmarshal(payload, &sr); err != nil {
				f.Close()
				return nil, err
			}
			out = append(out, Record{Topic: topic, Partition: part, Offset: offset, Key: sr.Key, Value: sr.Val, Timestamp: sr.Ts})
			offset++
		}
		f.Close()
	}
	return out, nil
}

func (b *Broker) Read(topic string, partition int, offset int64, max int) ([]Record, error) {
	_ = b
	_ = topic
	_ = partition
	_ = offset
	_ = max
	return nil, ErrNotImplemented
}

func (b *Broker) EndOffset(topic string, partition int) (int64, error) {
	_ = b
	_ = topic
	_ = partition
	return 0, ErrNotImplemented
}

func (b *Broker) Partitions(topic string) (int, error) {
	_ = b
	_ = topic
	return 0, ErrNotImplemented
}

func (b *Broker) rebalanceLocked(g *groupState) map[int]string {
	assign := map[int]string{}
	ts, ok := b.topics[g.topic]
	if !ok {
		return assign
	}
	members := []string{}
	for m := range g.members {
		members = append(members, m)
	}
	sort.Strings(members)
	if len(members) == 0 {
		g.fetch = map[string]map[int]int64{}
		return assign
	}
	newFetch := map[string]map[int]int64{}
	for _, m := range members {
		newFetch[m] = map[int]int64{}
	}
	for p := 0; p < ts.partitions; p++ {
		owner := members[p%len(members)]
		assign[p] = owner
		// preserve fetch pos if same member had it
		if old, ok := g.fetch[owner]; ok {
			if pos, ok2 := old[p]; ok2 {
				newFetch[owner][p] = pos
				continue
			}
		}
		newFetch[owner][p] = g.committed[p] // default 0
	}
	g.fetch = newFetch
	_ = b.saveGroups()
	return assign
}

func (b *Broker) JoinGroup(group, topic, member string) (map[int]string, error) {
	_ = b
	_ = group
	_ = topic
	_ = member
	return nil, ErrNotImplemented
}

func (b *Broker) LeaveGroup(group, member string) (map[int]string, error) {
	_ = b
	_ = group
	_ = member
	return nil, ErrNotImplemented
}

func (b *Broker) Assignment(group, member string) ([]int, error) {
	_ = b
	_ = group
	_ = member
	return nil, ErrNotImplemented
}

func (b *Broker) CommitOffset(group, topic string, partition int, offset int64) error {
	_ = b
	_ = group
	_ = topic
	_ = partition
	_ = offset
	return ErrNotImplemented
}

func (b *Broker) Committed(group, topic string, partition int) (int64, bool, error) {
	_ = b
	_ = group
	_ = topic
	_ = partition
	return 0, false, ErrNotImplemented
}

func (b *Broker) Poll(group, member, topic string, max int) ([]Record, error) {
	_ = b
	_ = group
	_ = member
	_ = topic
	_ = max
	return nil, ErrNotImplemented
}

func (b *Broker) Close() error {
	b.mu.Lock()
	defer b.mu.Unlock()
	if b.closed {
		return nil
	}
	for _, f := range b.files {
		f.Sync()
		f.Close()
	}
	b.files = map[string]*os.File{}
	b.closed = true
	return b.saveGroups()
}
