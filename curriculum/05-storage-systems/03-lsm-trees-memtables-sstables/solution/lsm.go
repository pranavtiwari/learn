package lsm

import (
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"hash/crc32"
	"hash/fnv"
	"io"
	"math/rand"
	"os"
	"path/filepath"
	"slices"
	"sort"
	"strconv"
	"strings"
	"sync"
)

// ErrKeyNotFound is returned when a key does not exist or has been deleted.
var ErrKeyNotFound = errors.New("key not found")

const (
	flagLive      byte   = 0
	flagTombstone byte   = 1
	sstMagic      uint32 = 0x4C534D31 // "LSM1"
	sstFooterSize        = 36         // 4 * uint64 offsets + 4B magic
	sparseStride         = 8
	maxSkipLevel         = 12
)

var errDBClosed = errors.New("lsm: database is closed")

// Options configures memtable flush and L0 compaction thresholds.
type Options struct {
	MemtableLimit int
	Level0Trigger int
}

// Entry is a single key-value pair returned by Scan.
type Entry struct {
	Key   string
	Value []byte
}

type memRecord struct {
	key       string
	value     []byte
	tombstone bool
}

// ---------------------------------------------------------------------------
// SkipList Memtable
// ---------------------------------------------------------------------------
type skipNode struct {
	rec     memRecord
	forward []*skipNode
}

type skipList struct {
	head  *skipNode
	level int
	size  int
	rng   *rand.Rand
}

func newSkipList() *skipList {
	return &skipList{
		head:  &skipNode{forward: make([]*skipNode, maxSkipLevel)},
		level: 1,
		rng:   rand.New(rand.NewSource(42)),
	}
}

func (s *skipList) randomLevel() int {
	lvl := 1
	for lvl < maxSkipLevel && s.rng.Intn(4) == 0 {
		lvl++
	}
	return lvl
}

func (s *skipList) put(key string, val []byte, tombstone bool) {
	update := make([]*skipNode, maxSkipLevel)
	cur := s.head
	for i := s.level - 1; i >= 0; i-- {
		for cur.forward[i] != nil && cur.forward[i].rec.key < key {
			cur = cur.forward[i]
		}
		update[i] = cur
	}
	next := cur.forward[0]
	cp := append([]byte(nil), val...)
	if next != nil && next.rec.key == key {
		next.rec.value = cp
		next.rec.tombstone = tombstone
		return
	}

	lvl := s.randomLevel()
	if lvl > s.level {
		for i := s.level; i < lvl; i++ {
			update[i] = s.head
		}
		s.level = lvl
	}
	node := &skipNode{
		rec:     memRecord{key: key, value: cp, tombstone: tombstone},
		forward: make([]*skipNode, lvl),
	}
	for i := 0; i < lvl; i++ {
		node.forward[i] = update[i].forward[i]
		update[i].forward[i] = node
	}
	s.size++
}

func (s *skipList) get(key string) (memRecord, bool) {
	cur := s.head
	for i := s.level - 1; i >= 0; i-- {
		for cur.forward[i] != nil && cur.forward[i].rec.key < key {
			cur = cur.forward[i]
		}
	}
	next := cur.forward[0]
	if next != nil && next.rec.key == key {
		return next.rec, true
	}
	return memRecord{}, false
}

func (s *skipList) all() []memRecord {
	out := make([]memRecord, 0, s.size)
	for cur := s.head.forward[0]; cur != nil; cur = cur.forward[0] {
		out = append(out, cur.rec)
	}
	return out
}

// ---------------------------------------------------------------------------
// Bloom Filter & SSTable
// ---------------------------------------------------------------------------
type bloomFilter struct {
	bits []byte
	m    uint64
}

func newBloomFilter(n int) *bloomFilter {
	m := uint64(max(64, n*10))
	return &bloomFilter{bits: make([]byte, (m+7)/8), m: m}
}

func hashPair(key string) (uint64, uint64) {
	h1 := fnv.New64a()
	_, _ = h1.Write([]byte(key))
	v1 := h1.Sum64()

	h2 := fnv.New64()
	_, _ = h2.Write([]byte{0xA5})
	_, _ = h2.Write([]byte(key))
	v2 := h2.Sum64() | 1
	return v1, v2
}

func (bf *bloomFilter) add(key string) {
	v1, v2 := hashPair(key)
	for i := uint64(0); i < 4; i++ {
		bit := (v1 + i*v2) % bf.m
		bf.bits[bit>>3] |= 1 << (bit & 7)
	}
}

func (bf *bloomFilter) mayContain(key string) bool {
	v1, v2 := hashPair(key)
	for i := uint64(0); i < 4; i++ {
		bit := (v1 + i*v2) % bf.m
		if bf.bits[bit>>3]&(1<<(bit&7)) == 0 {
			return false
		}
	}
	return true
}

type indexEntry struct {
	key    string
	offset int64
}

type ssTable struct {
	id     int
	level  int
	path   string
	minKey string
	maxKey string
	bloom  *bloomFilter
	index  []indexEntry
	dataEnd int64
}

func writeSSTable(path string, id, level int, records []memRecord) (*ssTable, error) {
	tmpPath := path + ".tmp"
	f, err := os.OpenFile(tmpPath, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o644)
	if err != nil {
		return nil, err
	}
	cleanup := func() {
		_ = f.Close()
		_ = os.Remove(tmpPath)
	}

	bf := newBloomFilter(len(records))
	var sparse []indexEntry
	var offset int64
	var minKey, maxKey string

	for i, rec := range records {
		if i == 0 {
			minKey = rec.key
		}
		maxKey = rec.key
		bf.add(rec.key)
		if i%sparseStride == 0 {
			sparse = append(sparse, indexEntry{key: rec.key, offset: offset})
		}

		flags := flagLive
		if rec.tombstone {
			flags = flagTombstone
		}
		buf := make([]byte, 9+len(rec.key)+len(rec.value))
		buf[0] = flags
		binary.BigEndian.PutUint32(buf[1:5], uint32(len(rec.key)))
		binary.BigEndian.PutUint32(buf[5:9], uint32(len(rec.value)))
		copy(buf[9:], rec.key)
		copy(buf[9+len(rec.key):], rec.value)
		if _, err := f.Write(buf); err != nil {
			cleanup()
			return nil, err
		}
		offset += int64(len(buf))
	}

	dataEnd := offset
	indexOffset := offset
	var hdr [4]byte
	binary.BigEndian.PutUint32(hdr[:], uint32(len(sparse)))
	if _, err := f.Write(hdr[:]); err != nil {
		cleanup()
		return nil, err
	}
	offset += 4
	for _, idx := range sparse {
		rec := make([]byte, 4+len(idx.key)+8)
		binary.BigEndian.PutUint32(rec[0:4], uint32(len(idx.key)))
		copy(rec[4:4+len(idx.key)], idx.key)
		binary.BigEndian.PutUint64(rec[4+len(idx.key):], uint64(idx.offset))
		if _, err := f.Write(rec); err != nil {
			cleanup()
			return nil, err
		}
		offset += int64(len(rec))
	}

	bloomOffset := offset
	var bHdr [12]byte
	binary.BigEndian.PutUint64(bHdr[0:8], bf.m)
	binary.BigEndian.PutUint32(bHdr[8:12], uint32(len(bf.bits)))
	if _, err := f.Write(bHdr[:]); err != nil {
		cleanup()
		return nil, err
	}
	if _, err := f.Write(bf.bits); err != nil {
		cleanup()
		return nil, err
	}
	offset += int64(len(bHdr) + len(bf.bits))

	metaOffset := offset
	metaBuf := make([]byte, 8+len(minKey)+len(maxKey))
	binary.BigEndian.PutUint32(metaBuf[0:4], uint32(len(minKey)))
	copy(metaBuf[4:4+len(minKey)], minKey)
	binary.BigEndian.PutUint32(metaBuf[4+len(minKey):8+len(minKey)], uint32(len(maxKey)))
	copy(metaBuf[8+len(minKey):], maxKey)
	if _, err := f.Write(metaBuf); err != nil {
		cleanup()
		return nil, err
	}

	var footer [sstFooterSize]byte
	binary.BigEndian.PutUint64(footer[0:8], uint64(dataEnd))
	binary.BigEndian.PutUint64(footer[8:16], uint64(indexOffset))
	binary.BigEndian.PutUint64(footer[16:24], uint64(bloomOffset))
	binary.BigEndian.PutUint64(footer[24:32], uint64(metaOffset))
	binary.BigEndian.PutUint32(footer[32:36], sstMagic)
	if _, err := f.Write(footer[:]); err != nil {
		cleanup()
		return nil, err
	}
	if err := f.Sync(); err != nil {
		cleanup()
		return nil, err
	}
	if err := f.Close(); err != nil {
		_ = os.Remove(tmpPath)
		return nil, err
	}
	if err := os.Rename(tmpPath, path); err != nil {
		return nil, err
	}

	return &ssTable{
		id:      id,
		level:   level,
		path:    path,
		minKey:  minKey,
		maxKey:  maxKey,
		bloom:   bf,
		index:   sparse,
		dataEnd: dataEnd,
	}, nil
}

func openSSTable(path string, id, level int) (*ssTable, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()

	info, err := f.Stat()
	if err != nil {
		return nil, err
	}
	if info.Size() < sstFooterSize {
		return nil, fmt.Errorf("corrupt sstable %s", path)
	}
	var footer [sstFooterSize]byte
	if _, err := f.ReadAt(footer[:], info.Size()-sstFooterSize); err != nil {
		return nil, err
	}
	if binary.BigEndian.Uint32(footer[32:36]) != sstMagic {
		return nil, fmt.Errorf("invalid sstable magic in %s", path)
	}

	dataEnd := int64(binary.BigEndian.Uint64(footer[0:8]))
	indexOffset := int64(binary.BigEndian.Uint64(footer[8:16]))
	bloomOffset := int64(binary.BigEndian.Uint64(footer[16:24]))
	metaOffset := int64(binary.BigEndian.Uint64(footer[24:32]))
	footerStart := info.Size() - sstFooterSize
	if dataEnd < 0 || indexOffset < dataEnd || bloomOffset < indexOffset || metaOffset < bloomOffset || metaOffset > footerStart {
		return nil, fmt.Errorf("corrupt sstable offsets in %s", path)
	}

	// Read sparse index with bounds checks against bloomOffset
	if _, err := f.Seek(indexOffset, io.SeekStart); err != nil {
		return nil, err
	}
	if bloomOffset-indexOffset < 4 {
		return nil, fmt.Errorf("corrupt sstable index header in %s", path)
	}
	var countBuf [4]byte
	if _, err := io.ReadFull(f, countBuf[:]); err != nil {
		return nil, err
	}
	nIdx := binary.BigEndian.Uint32(countBuf[:])
	idxPos := indexOffset + 4
	if uint64(nIdx)*12 > uint64(bloomOffset-idxPos) {
		return nil, fmt.Errorf("corrupt sstable index count in %s", path)
	}
	sparse := make([]indexEntry, 0, int(nIdx))
	for i := uint32(0); i < nIdx; i++ {
		if bloomOffset-idxPos < 4 {
			return nil, fmt.Errorf("corrupt sstable index entry in %s", path)
		}
		var kLenBuf [4]byte
		if _, err := io.ReadFull(f, kLenBuf[:]); err != nil {
			return nil, err
		}
		idxPos += 4
		kLen := binary.BigEndian.Uint32(kLenBuf[:])
		if uint64(kLen)+8 > uint64(bloomOffset-idxPos) {
			return nil, fmt.Errorf("corrupt sstable index key length in %s", path)
		}
		buf := make([]byte, int(kLen)+8)
		if _, err := io.ReadFull(f, buf); err != nil {
			return nil, err
		}
		idxPos += int64(len(buf))
		sparse = append(sparse, indexEntry{
			key:    string(buf[:kLen]),
			offset: int64(binary.BigEndian.Uint64(buf[kLen:])),
		})
	}

	// Read bloom filter with bounds & parameter validation
	if _, err := f.Seek(bloomOffset, io.SeekStart); err != nil {
		return nil, err
	}
	if metaOffset-bloomOffset < 12 {
		return nil, fmt.Errorf("corrupt sstable bloom header in %s", path)
	}
	var bHdr [12]byte
	if _, err := io.ReadFull(f, bHdr[:]); err != nil {
		return nil, err
	}
	m := binary.BigEndian.Uint64(bHdr[0:8])
	bLen := binary.BigEndian.Uint32(bHdr[8:12])
	bloomRemaining := metaOffset - (bloomOffset + 12)
	if m == 0 || bLen == 0 || uint64(bLen) > uint64(bloomRemaining) || uint64(bLen)*8 < m {
		return nil, fmt.Errorf("corrupt sstable bloom filter in %s", path)
	}
	bits := make([]byte, int(bLen))
	if _, err := io.ReadFull(f, bits); err != nil {
		return nil, err
	}

	// Read minKey / maxKey metadata without scanning the data block
	if _, err := f.Seek(metaOffset, io.SeekStart); err != nil {
		return nil, err
	}
	metaLen := footerStart - metaOffset
	if metaLen < 8 {
		return nil, fmt.Errorf("corrupt sstable metadata in %s", path)
	}
	metaBuf := make([]byte, int(metaLen))
	if _, err := io.ReadFull(f, metaBuf); err != nil {
		return nil, err
	}
	minLen := binary.BigEndian.Uint32(metaBuf[0:4])
	if uint64(minLen)+8 > uint64(len(metaBuf)) {
		return nil, fmt.Errorf("corrupt sstable minKey in %s", path)
	}
	minKey := string(metaBuf[4 : 4+minLen])
	maxLenOff := 4 + int(minLen)
	maxLen := binary.BigEndian.Uint32(metaBuf[maxLenOff : maxLenOff+4])
	if uint64(maxLenOff)+4+uint64(maxLen) != uint64(len(metaBuf)) {
		return nil, fmt.Errorf("corrupt sstable maxKey in %s", path)
	}
	maxKey := string(metaBuf[maxLenOff+4:])

	return &ssTable{
		id:      id,
		level:   level,
		path:    path,
		minKey:  minKey,
		maxKey:  maxKey,
		bloom:   &bloomFilter{bits: bits, m: m},
		index:   sparse,
		dataEnd: dataEnd,
	}, nil
}

func readSSTRecordAt(f *os.File, pos, dataEnd int64) (memRecord, int64, error) {
	if dataEnd-pos < 9 {
		return memRecord{}, pos, errors.New("corrupt sstable record header")
	}
	var hdr [9]byte
	if _, err := io.ReadFull(f, hdr[:]); err != nil {
		return memRecord{}, pos, err
	}
	kLen := binary.BigEndian.Uint32(hdr[1:5])
	vLen := binary.BigEndian.Uint32(hdr[5:9])
	recLen := uint64(kLen) + uint64(vLen)
	if recLen > uint64(dataEnd-pos-9) {
		return memRecord{}, pos, errors.New("corrupt sstable record length exceeds data block")
	}
	body := make([]byte, int(recLen))
	if _, err := io.ReadFull(f, body); err != nil {
		return memRecord{}, pos, err
	}
	nextPos := pos + 9 + int64(recLen)
	return memRecord{
		key:       string(body[:kLen]),
		value:     bytes.Clone(body[kLen:]),
		tombstone: hdr[0] == flagTombstone,
	}, nextPos, nil
}

func (t *ssTable) get(key string) (memRecord, bool, error) {
	if t.dataEnd == 0 || key < t.minKey || key > t.maxKey {
		return memRecord{}, false, nil
	}
	if !t.bloom.mayContain(key) {
		return memRecord{}, false, nil
	}

	startOff := int64(0)
	idx := sort.Search(len(t.index), func(i int) bool {
		return t.index[i].key > key
	}) - 1
	if idx >= 0 {
		startOff = t.index[idx].offset
	}

	f, err := os.Open(t.path)
	if err != nil {
		return memRecord{}, false, err
	}
	defer f.Close()

	if _, err := f.Seek(startOff, io.SeekStart); err != nil {
		return memRecord{}, false, err
	}
	pos := startOff
	for pos < t.dataEnd {
		rec, nextPos, err := readSSTRecordAt(f, pos, t.dataEnd)
		if err != nil {
			return memRecord{}, false, err
		}
		pos = nextPos
		if rec.key == key {
			return rec, true, nil
		}
		if rec.key > key {
			return memRecord{}, false, nil
		}
	}
	return memRecord{}, false, nil
}

func (t *ssTable) scanRange(start, end string) ([]memRecord, error) {
	if t.dataEnd == 0 || start >= end || t.maxKey < start || t.minKey >= end {
		return nil, nil
	}
	startOff := int64(0)
	idx := sort.Search(len(t.index), func(i int) bool {
		return t.index[i].key > start
	}) - 1
	if idx >= 0 {
		startOff = t.index[idx].offset
	}

	f, err := os.Open(t.path)
	if err != nil {
		return nil, err
	}
	defer f.Close()

	if _, err := f.Seek(startOff, io.SeekStart); err != nil {
		return nil, err
	}
	var out []memRecord
	pos := startOff
	for pos < t.dataEnd {
		rec, nextPos, err := readSSTRecordAt(f, pos, t.dataEnd)
		if err != nil {
			return nil, err
		}
		pos = nextPos
		if rec.key < start {
			continue
		}
		if rec.key >= end {
			break
		}
		out = append(out, rec)
	}
	return out, nil
}

func (t *ssTable) readAll() ([]memRecord, error) {
	f, err := os.Open(t.path)
	if err != nil {
		return nil, err
	}
	defer f.Close()

	var out []memRecord
	var pos int64
	for pos < t.dataEnd {
		rec, nextPos, err := readSSTRecordAt(f, pos, t.dataEnd)
		if err != nil {
			return nil, err
		}
		pos = nextPos
		out = append(out, rec)
	}
	return out, nil
}

// ---------------------------------------------------------------------------
// WAL & DB
// ---------------------------------------------------------------------------
type DB struct {
	mu      sync.RWMutex
	dir     string
	opts    Options
	walPath string
	walFile *os.File
	mem     *skipList
	tables  []*ssTable // sorted newest-first (highest id first)
	nextSeq int
}

func parseSSTFilename(name string) (id int, level int, ok bool) {
	if !strings.HasPrefix(name, "sst-") || !strings.HasSuffix(name, ".db") {
		return 0, 0, false
	}
	stem := strings.TrimSuffix(strings.TrimPrefix(name, "sst-"), ".db")
	parts := strings.Split(stem, "-L")
	if len(parts) != 2 {
		return 0, 0, false
	}
	seq, err1 := strconv.Atoi(parts[0])
	lvl, err2 := strconv.Atoi(parts[1])
	if err1 != nil || err2 != nil {
		return 0, 0, false
	}
	return seq, lvl, true
}

// Open opens or creates an LSM-Tree database in dir.
func Open(dir string, opts Options) (*DB, error) {
	if opts.MemtableLimit <= 0 {
		opts.MemtableLimit = 64
	}
	if opts.Level0Trigger <= 0 {
		opts.Level0Trigger = 4
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return nil, err
	}

	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil, err
	}

	var tables []*ssTable
	maxSeq := 0
	for _, ent := range entries {
		if ent.IsDir() {
			continue
		}
		if seq, lvl, ok := parseSSTFilename(ent.Name()); ok {
			t, err := openSSTable(filepath.Join(dir, ent.Name()), seq, lvl)
			if err != nil {
				return nil, err
			}
			tables = append(tables, t)
			if seq > maxSeq {
				maxSeq = seq
			}
		}
	}
	// Newest first
	slices.SortFunc(tables, func(a, b *ssTable) int {
		return b.id - a.id
	})

	walPath := filepath.Join(dir, "wal.log")
	wf, err := os.OpenFile(walPath, os.O_CREATE|os.O_RDWR, 0o644)
	if err != nil {
		return nil, err
	}

	db := &DB{
		dir:     dir,
		opts:    opts,
		walPath: walPath,
		walFile: wf,
		mem:     newSkipList(),
		tables:  tables,
		nextSeq: maxSeq + 1,
	}
	if err := db.replayWAL(); err != nil {
		_ = wf.Close()
		return nil, err
	}
	return db, nil
}

func (db *DB) replayWAL() error {
	info, err := db.walFile.Stat()
	if err != nil {
		return err
	}
	walSize := info.Size()
	if _, err := db.walFile.Seek(0, io.SeekStart); err != nil {
		return err
	}
	var validOff int64
	var hdr [13]byte // 4B CRC + 1B flags + 4B kLen + 4B vLen
	for validOff+13 <= walSize {
		if _, err := io.ReadFull(db.walFile, hdr[:]); err != nil {
			break
		}
		expectedCRC := binary.BigEndian.Uint32(hdr[0:4])
		flags := hdr[4]
		kLen := binary.BigEndian.Uint32(hdr[5:9])
		vLen := binary.BigEndian.Uint32(hdr[9:13])
		recLen := uint64(kLen) + uint64(vLen)
		if recLen > uint64(walSize-validOff-13) {
			break
		}

		body := make([]byte, int(recLen))
		if _, err := io.ReadFull(db.walFile, body); err != nil {
			break
		}
		h := crc32.NewIEEE()
		_, _ = h.Write(hdr[4:])
		_, _ = h.Write(body)
		if h.Sum32() != expectedCRC {
			break
		}

		db.mem.put(string(body[:kLen]), body[kLen:], flags == flagTombstone)
		validOff += int64(13) + int64(recLen)
	}
	if err := db.walFile.Truncate(validOff); err != nil {
		return err
	}
	_, err = db.walFile.Seek(validOff, io.SeekStart)
	return err
}

func (db *DB) appendWAL(flags byte, key string, value []byte) error {
	buf := make([]byte, 13+len(key)+len(value))
	buf[4] = flags
	binary.BigEndian.PutUint32(buf[5:9], uint32(len(key)))
	binary.BigEndian.PutUint32(buf[9:13], uint32(len(value)))
	copy(buf[13:], key)
	copy(buf[13+len(key):], value)
	binary.BigEndian.PutUint32(buf[0:4], crc32.ChecksumIEEE(buf[4:]))

	if _, err := db.walFile.Write(buf); err != nil {
		return err
	}
	return db.walFile.Sync()
}

func (db *DB) flushMemtableOnlyLocked() error {
	if db.mem.size == 0 {
		return nil
	}
	seq := db.nextSeq
	db.nextSeq++
	name := fmt.Sprintf("sst-%06d-L0.db", seq)
	t, err := writeSSTable(filepath.Join(db.dir, name), seq, 0, db.mem.all())
	if err != nil {
		return err
	}
	db.tables = append([]*ssTable{t}, db.tables...)
	db.mem = newSkipList()

	if err := db.walFile.Truncate(0); err != nil {
		return err
	}
	if _, err := db.walFile.Seek(0, io.SeekStart); err != nil {
		return err
	}
	return db.walFile.Sync()
}

func (db *DB) flushMemtableLocked() error {
	if err := db.flushMemtableOnlyLocked(); err != nil {
		return err
	}
	l0Count := 0
	for _, tbl := range db.tables {
		if tbl.level == 0 {
			l0Count++
		}
	}
	if l0Count >= db.opts.Level0Trigger {
		return db.compactLocked()
	}
	return nil
}

// Put writes or updates key with value.
func (db *DB) Put(key string, value []byte) error {
	db.mu.Lock()
	defer db.mu.Unlock()
	if db.walFile == nil {
		return errDBClosed
	}

	if err := db.appendWAL(flagLive, key, value); err != nil {
		return err
	}
	db.mem.put(key, value, false)
	if db.mem.size >= db.opts.MemtableLimit {
		return db.flushMemtableLocked()
	}
	return nil
}

// Delete inserts a tombstone for key.
func (db *DB) Delete(key string) error {
	db.mu.Lock()
	defer db.mu.Unlock()
	if db.walFile == nil {
		return errDBClosed
	}

	if err := db.appendWAL(flagTombstone, key, nil); err != nil {
		return err
	}
	db.mem.put(key, nil, true)
	if db.mem.size >= db.opts.MemtableLimit {
		return db.flushMemtableLocked()
	}
	return nil
}

// Get retrieves value for key, or ErrKeyNotFound if absent/tombstoned.
func (db *DB) Get(key string) ([]byte, error) {
	db.mu.RLock()
	defer db.mu.RUnlock()
	if db.walFile == nil {
		return nil, errDBClosed
	}

	if rec, ok := db.mem.get(key); ok {
		if rec.tombstone {
			return nil, ErrKeyNotFound
		}
		return bytes.Clone(rec.value), nil
	}

	for _, t := range db.tables {
		rec, found, err := t.get(key)
		if err != nil {
			return nil, err
		}
		if found {
			if rec.tombstone {
				return nil, ErrKeyNotFound
			}
			return bytes.Clone(rec.value), nil
		}
	}
	return nil, ErrKeyNotFound
}

// Scan returns sorted live entries with start <= key < end.
func (db *DB) Scan(start, end string) ([]Entry, error) {
	db.mu.RLock()
	defer db.mu.RUnlock()
	if db.walFile == nil {
		return nil, errDBClosed
	}
	if start >= end {
		return nil, nil
	}

	// Collect newest version per key: iterate oldest -> newest so newer overwrites older
	latest := make(map[string]memRecord)
	for i := len(db.tables) - 1; i >= 0; i-- {
		recs, err := db.tables[i].scanRange(start, end)
		if err != nil {
			return nil, err
		}
		for _, r := range recs {
			latest[r.key] = r
		}
	}
	for _, r := range db.mem.all() {
		if r.key >= start && r.key < end {
			latest[r.key] = r
		}
	}

	keys := make([]string, 0, len(latest))
	for k, r := range latest {
		if !r.tombstone {
			keys = append(keys, k)
		}
	}
	slices.Sort(keys)

	out := make([]Entry, 0, len(keys))
	for _, k := range keys {
		out = append(out, Entry{Key: k, Value: bytes.Clone(latest[k].value)})
	}
	return out, nil
}

func (db *DB) compactLocked() error {
	if len(db.tables) == 0 {
		return nil
	}
	latest := make(map[string]memRecord)
	// Oldest -> newest
	for i := len(db.tables) - 1; i >= 0; i-- {
		recs, err := db.tables[i].readAll()
		if err != nil {
			return err
		}
		for _, r := range recs {
			latest[r.key] = r
		}
	}

	keys := make([]string, 0, len(latest))
	for k, r := range latest {
		if !r.tombstone {
			keys = append(keys, k)
		}
	}
	slices.Sort(keys)

	merged := make([]memRecord, 0, len(keys))
	for _, k := range keys {
		merged = append(merged, latest[k])
	}

	oldTables := db.tables
	var newTables []*ssTable
	if len(merged) > 0 {
		seq := db.nextSeq
		db.nextSeq++
		name := fmt.Sprintf("sst-%06d-L1.db", seq)
		t, err := writeSSTable(filepath.Join(db.dir, name), seq, 1, merged)
		if err != nil {
			return err
		}
		newTables = []*ssTable{t}
	}
	db.tables = newTables

	for _, old := range oldTables {
		_ = os.Remove(old.path)
	}
	return nil
}

// Compact merges all SSTables into a single clean L1 SSTable.
func (db *DB) Compact() error {
	db.mu.Lock()
	defer db.mu.Unlock()
	if db.walFile == nil {
		return errDBClosed
	}
	if err := db.flushMemtableOnlyLocked(); err != nil {
		return err
	}
	return db.compactLocked()
}

// SSTableCount returns the total number of on-disk SSTables.
func (db *DB) SSTableCount() int {
	db.mu.RLock()
	defer db.mu.RUnlock()
	return len(db.tables)
}

// Close flushes WAL/handles and closes the database.
func (db *DB) Close() error {
	db.mu.Lock()
	defer db.mu.Unlock()

	if db.walFile == nil {
		return nil
	}
	syncErr := db.walFile.Sync()
	closeErr := db.walFile.Close()
	db.walFile = nil
	if syncErr != nil {
		return syncErr
	}
	return closeErr
}
