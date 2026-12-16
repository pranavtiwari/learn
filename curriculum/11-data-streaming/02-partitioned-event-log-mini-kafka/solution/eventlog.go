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
	if dir == "" {
		return nil, fmt.Errorf("%w: empty dir", ErrInvalidInput)
	}
	if segmentMaxBytes <= 0 {
		return nil, fmt.Errorf("%w: segmentMaxBytes must be > 0", ErrInvalidInput)
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return nil, err
	}
	b := &Broker{dir: dir, segmentMax: int64(segmentMaxBytes), topics: map[string]*topicState{}, groups: map[string]*groupState{}, files: map[string]*os.File{}}
	// discover topics: dirs named topic=<name> with meta.json, or files <topic>-p<p>-s<s>.log
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil, err
	}
	for _, e := range entries {
		if !e.IsDir() {
			continue
		}
		name := e.Name()
		metaPath := filepath.Join(dir, name, "meta.json")
		data, err := os.ReadFile(metaPath)
		if err != nil {
			continue
		}
		var m struct {
			Partitions int `json:"partitions"`
		}
		if json.Unmarshal(data, &m) != nil || m.Partitions <= 0 {
			continue
		}
		ts := &topicState{name: name, partitions: m.Partitions, segments: make([][]string, m.Partitions), segSizes: make([]int64, m.Partitions), ends: make([]int64, m.Partitions)}
		for p := 0; p < m.Partitions; p++ {
			pdir := filepath.Join(dir, name, fmt.Sprintf("p%d", p))
			files, _ := filepath.Glob(filepath.Join(pdir, "*.log"))
			sort.Strings(files)
			ts.segments[p] = files
			// count records & last segment size
			var count int64
			var lastSize int64
			for i, fp := range files {
				c, err := countRecords(fp)
				if err != nil {
					return nil, err
				}
				count += c
				if i == len(files)-1 {
					if st, err := os.Stat(fp); err == nil {
						lastSize = st.Size()
					}
				}
			}
			ts.ends[p] = count
			ts.segSizes[p] = lastSize
			ts.rr += uint64(count)
		}
		b.topics[name] = ts
	}
	// load groups (DTO format written by saveGroups)
	if data, err := os.ReadFile(filepath.Join(b.dir, "groups.json")); err == nil && len(data) > 0 {
		var dtos map[string]groupDTO
		if json.Unmarshal(data, &dtos) == nil {
			for k, dto := range dtos {
				g := &groupState{name: dto.Name, topic: dto.Topic, members: map[string]bool{}, committed: map[int]int64{}, fetch: map[string]map[int]int64{}}
				if g.name == "" {
					g.name = k
				}
				for _, m := range dto.Members {
					g.members[m] = true
				}
				for ps, off := range dto.Committed {
					var pi int
					fmt.Sscanf(ps, "%d", &pi)
					g.committed[pi] = off
				}
				b.groups[k] = g
				b.rebalanceLocked(g)
			}
		}
	}
	return b, nil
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
	b.mu.Lock()
	defer b.mu.Unlock()
	if err := b.checkOpen(); err != nil {
		return err
	}
	if name == "" || strings.ContainsAny(name, "/\\") || partitions <= 0 {
		return fmt.Errorf("%w: bad topic name or partitions", ErrInvalidInput)
	}
	if _, ok := b.topics[name]; ok {
		return ErrTopicExists
	}
	meta := map[string]int{"partitions": partitions}
	data, _ := json.Marshal(meta)
	tdir := filepath.Join(b.dir, name)
	if err := os.MkdirAll(tdir, 0o755); err != nil {
		return err
	}
	if err := os.WriteFile(filepath.Join(tdir, "meta.json"), data, 0o644); err != nil {
		return err
	}
	b.topics[name] = &topicState{name: name, partitions: partitions, segments: make([][]string, partitions), segSizes: make([]int64, partitions), ends: make([]int64, partitions)}
	return nil
}

func (b *Broker) Append(topic, key string, value []byte) (int, int64, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if err := b.checkOpen(); err != nil {
		return 0, 0, err
	}
	ts, ok := b.topics[topic]
	if !ok {
		return 0, 0, ErrTopicNotFound
	}
	var part int
	if key != "" {
		part = int(hashKey(key) % uint64(ts.partitions))
	} else {
		part = int(ts.rr % uint64(ts.partitions))
		ts.rr++
	}
	b.clock++
	rec := storedRecord{Key: key, Val: append([]byte(nil), value...), Ts: b.clock}
	frame, err := encodeRecordFrame(rec)
	if err != nil {
		return 0, 0, err
	}
	// roll segment if needed (and current segment non-empty)
	if ts.segSizes[part] > 0 && ts.segSizes[part]+int64(len(frame)) > b.segmentMax {
		// new segment: index = len(segments)
	}
	segIdx := len(ts.segments[part])
	// current segment path: if none or rolled, create new
	var segPath string
	if segIdx == 0 {
		segPath = filepath.Join(b.dir, topic, fmt.Sprintf("p%d", part), "000000.log")
		ts.segments[part] = append(ts.segments[part], segPath)
	} else if ts.segSizes[part] > 0 && ts.segSizes[part]+int64(len(frame)) > b.segmentMax {
		segPath = filepath.Join(b.dir, topic, fmt.Sprintf("p%d", part), fmt.Sprintf("%06d.log", segIdx))
		ts.segments[part] = append(ts.segments[part], segPath)
		ts.segSizes[part] = 0
	} else {
		segPath = ts.segments[part][len(ts.segments[part])-1]
	}
	f, err := b.openAppend(segPath)
	if err != nil {
		return 0, 0, err
	}
	if _, err := f.Write(frame); err != nil {
		return 0, 0, err
	}
	if err := f.Sync(); err != nil {
		return 0, 0, err
	}
	offset := ts.ends[part]
	ts.ends[part]++
	ts.segSizes[part] += int64(len(frame))
	// sparse index: every 16 records write offset->position (best effort file)
	return part, offset, nil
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
	b.mu.Lock()
	defer b.mu.Unlock()
	if err := b.checkOpen(); err != nil {
		return nil, err
	}
	ts, ok := b.topics[topic]
	if !ok {
		return nil, ErrTopicNotFound
	}
	if partition < 0 || partition >= ts.partitions {
		return nil, ErrInvalidPartition
	}
	if offset < 0 || offset > ts.ends[partition] {
		return nil, ErrOffsetOutOfRange
	}
	if max <= 0 {
		return nil, fmt.Errorf("%w: max must be > 0", ErrInvalidInput)
	}
	recs, err := b.readPartition(topic, partition)
	if err != nil {
		return nil, err
	}
	if offset >= int64(len(recs)) {
		return []Record{}, nil
	}
	end := offset + int64(max)
	if end > int64(len(recs)) {
		end = int64(len(recs))
	}
	out := make([]Record, 0, end-offset)
	out = append(out, recs[offset:end]...)
	return out, nil
}

func (b *Broker) EndOffset(topic string, partition int) (int64, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if err := b.checkOpen(); err != nil {
		return 0, err
	}
	ts, ok := b.topics[topic]
	if !ok {
		return 0, ErrTopicNotFound
	}
	if partition < 0 || partition >= ts.partitions {
		return 0, ErrInvalidPartition
	}
	return ts.ends[partition], nil
}

func (b *Broker) Partitions(topic string) (int, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if err := b.checkOpen(); err != nil {
		return 0, err
	}
	ts, ok := b.topics[topic]
	if !ok {
		return 0, ErrTopicNotFound
	}
	return ts.partitions, nil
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
	b.mu.Lock()
	defer b.mu.Unlock()
	if err := b.checkOpen(); err != nil {
		return nil, err
	}
	if group == "" || member == "" {
		return nil, fmt.Errorf("%w: empty group/member", ErrInvalidInput)
	}
	ts, ok := b.topics[topic]
	if !ok {
		return nil, ErrTopicNotFound
	}
	_ = ts
	g, ok := b.groups[group]
	if !ok {
		g = &groupState{name: group, topic: topic, members: map[string]bool{}, committed: map[int]int64{}, fetch: map[string]map[int]int64{}}
		b.groups[group] = g
	} else if g.topic != topic {
		return nil, fmt.Errorf("%w: group bound to topic %s", ErrInvalidInput, g.topic)
	}
	g.members[member] = true
	assign := b.rebalanceLocked(g)
	return assign, nil
}

func (b *Broker) LeaveGroup(group, member string) (map[int]string, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if err := b.checkOpen(); err != nil {
		return nil, err
	}
	g, ok := b.groups[group]
	if !ok {
		return nil, ErrGroupNotFound
	}
	if !g.members[member] {
		return nil, ErrMemberNotFound
	}
	delete(g.members, member)
	assign := b.rebalanceLocked(g)
	return assign, nil
}

func (b *Broker) Assignment(group, member string) ([]int, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if err := b.checkOpen(); err != nil {
		return nil, err
	}
	g, ok := b.groups[group]
	if !ok {
		return nil, ErrGroupNotFound
	}
	if !g.members[member] {
		return nil, ErrMemberNotFound
	}
	fm := g.fetch[member]
	out := []int{}
	for p := range fm {
		out = append(out, p)
	}
	sort.Ints(out)
	return out, nil
}

func (b *Broker) CommitOffset(group, topic string, partition int, offset int64) error {
	b.mu.Lock()
	defer b.mu.Unlock()
	if err := b.checkOpen(); err != nil {
		return err
	}
	g, ok := b.groups[group]
	if !ok {
		return ErrGroupNotFound
	}
	if g.topic != topic {
		return fmt.Errorf("%w: group topic mismatch", ErrInvalidInput)
	}
	ts, ok := b.topics[topic]
	if !ok {
		return ErrTopicNotFound
	}
	if partition < 0 || partition >= ts.partitions {
		return ErrInvalidPartition
	}
	if offset < 0 || offset > ts.ends[partition] {
		return ErrOffsetOutOfRange
	}
	g.committed[partition] = offset
	// advance fetch for current owner(s) if behind? keep fetch as-is if already >= committed; else set
	for _, fm := range g.fetch {
		if pos, ok := fm[partition]; ok && pos < offset {
			fm[partition] = offset
		}
	}
	return b.saveGroups()
}

func (b *Broker) Committed(group, topic string, partition int) (int64, bool, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if err := b.checkOpen(); err != nil {
		return 0, false, err
	}
	g, ok := b.groups[group]
	if !ok {
		return 0, false, ErrGroupNotFound
	}
	v, ok2 := g.committed[partition]
	return v, ok2, nil
}

func (b *Broker) Poll(group, member, topic string, max int) ([]Record, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if err := b.checkOpen(); err != nil {
		return nil, err
	}
	if max <= 0 {
		return nil, fmt.Errorf("%w: max must be > 0", ErrInvalidInput)
	}
	g, ok := b.groups[group]
	if !ok {
		return nil, ErrGroupNotFound
	}
	if !g.members[member] {
		return nil, ErrMemberNotFound
	}
	if g.topic != topic {
		return nil, fmt.Errorf("%w: group topic mismatch", ErrInvalidInput)
	}
	fm := g.fetch[member]
	parts := []int{}
	for p := range fm {
		parts = append(parts, p)
	}
	sort.Ints(parts)
	var out []Record
	for _, p := range parts {
		if len(out) >= max {
			break
		}
		recs, err := b.readPartition(topic, p)
		if err != nil {
			return nil, err
		}
		pos := fm[p]
		for pos < int64(len(recs)) && len(out) < max {
			out = append(out, recs[pos])
			pos++
		}
		fm[p] = pos
	}
	if out == nil {
		out = []Record{}
	}
	return out, nil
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
