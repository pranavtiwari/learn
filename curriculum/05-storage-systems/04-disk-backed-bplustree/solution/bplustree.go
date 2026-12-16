package bplustree

import (
	"bytes"
	"container/list"
	"encoding/binary"
	"errors"
	"fmt"
	"os"
	"sort"
	"sync"
)

// PageSize is the fixed on-disk page size (4 KB).
const PageSize = 4096

// ErrKeyNotFound is returned when a key does not exist in the B+Tree.
var ErrKeyNotFound = errors.New("key not found")

var errTreeClosed = errors.New("bplustree: tree is closed")

const (
	treeMagic    uint32 = 0x42505431 // "BPT1"
	pageInternal byte   = 1
	pageLeaf     byte   = 2
	nodeHeader          = 7 // 1B type + 2B count + 4B nextPage(leaf) or child0(internal)
)

// Entry represents a key-value pair stored in the B+Tree.
type Entry struct {
	Key   string
	Value []byte
}

// ---------------------------------------------------------------------------
// On-disk Page Serialization
// ---------------------------------------------------------------------------
type leafNode struct {
	entries  []Entry
	nextPage uint32
}

type internalNode struct {
	keys     []string
	children []uint32 // len(children) == len(keys) + 1
}

func leafSize(entries []Entry) int {
	sz := nodeHeader
	for _, e := range entries {
		sz += 6 + len(e.Key) + len(e.Value)
	}
	return sz
}

func internalSize(keys []string) int {
	sz := nodeHeader
	for _, k := range keys {
		sz += 6 + len(k)
	}
	return sz
}

func encodeLeaf(n *leafNode) ([PageSize]byte, error) {
	var buf [PageSize]byte
	if leafSize(n.entries) > PageSize {
		return buf, errors.New("bplustree: leaf page overflow")
	}
	buf[0] = pageLeaf
	binary.BigEndian.PutUint16(buf[1:3], uint16(len(n.entries)))
	binary.BigEndian.PutUint32(buf[3:7], n.nextPage)
	off := nodeHeader
	for _, e := range n.entries {
		binary.BigEndian.PutUint16(buf[off:off+2], uint16(len(e.Key)))
		binary.BigEndian.PutUint32(buf[off+2:off+6], uint32(len(e.Value)))
		off += 6
		copy(buf[off:], e.Key)
		off += len(e.Key)
		copy(buf[off:], e.Value)
		off += len(e.Value)
	}
	return buf, nil
}

func decodeLeaf(buf *[PageSize]byte) (*leafNode, error) {
	if buf[0] != pageLeaf {
		return nil, fmt.Errorf("bplustree: expected leaf page, got type %d", buf[0])
	}
	count := int(binary.BigEndian.Uint16(buf[1:3]))
	if count > (PageSize-nodeHeader)/6 {
		return nil, errors.New("bplustree: corrupt leaf entry count")
	}
	nextPage := binary.BigEndian.Uint32(buf[3:7])
	entries := make([]Entry, 0, count)
	off := nodeHeader
	for i := 0; i < count; i++ {
		if off+6 > PageSize {
			return nil, errors.New("bplustree: corrupt leaf entry header")
		}
		kLen := int(binary.BigEndian.Uint16(buf[off : off+2]))
		vLen := int(binary.BigEndian.Uint32(buf[off+2 : off+6]))
		off += 6
		if uint64(kLen)+uint64(vLen) > uint64(PageSize-off) {
			return nil, errors.New("bplustree: corrupt leaf entry bounds")
		}
		key := string(buf[off : off+kLen])
		off += kLen
		val := bytes.Clone(buf[off : off+vLen])
		off += vLen
		entries = append(entries, Entry{Key: key, Value: val})
	}
	return &leafNode{entries: entries, nextPage: nextPage}, nil
}

func encodeInternal(n *internalNode) ([PageSize]byte, error) {
	var buf [PageSize]byte
	if internalSize(n.keys) > PageSize {
		return buf, errors.New("bplustree: internal page overflow")
	}
	if len(n.children) != len(n.keys)+1 {
		return buf, errors.New("bplustree: invalid internal node children count")
	}
	buf[0] = pageInternal
	binary.BigEndian.PutUint16(buf[1:3], uint16(len(n.keys)))
	binary.BigEndian.PutUint32(buf[3:7], n.children[0])
	off := nodeHeader
	for i, k := range n.keys {
		binary.BigEndian.PutUint16(buf[off:off+2], uint16(len(k)))
		off += 2
		copy(buf[off:], k)
		off += len(k)
		binary.BigEndian.PutUint32(buf[off:off+4], n.children[i+1])
		off += 4
	}
	return buf, nil
}

func decodeInternal(buf *[PageSize]byte) (*internalNode, error) {
	if buf[0] != pageInternal {
		return nil, fmt.Errorf("bplustree: expected internal page, got type %d", buf[0])
	}
	count := int(binary.BigEndian.Uint16(buf[1:3]))
	if count > (PageSize-nodeHeader)/6 {
		return nil, errors.New("bplustree: corrupt internal entry count")
	}
	c0 := binary.BigEndian.Uint32(buf[3:7])
	keys := make([]string, 0, count)
	children := make([]uint32, 0, count+1)
	children = append(children, c0)
	off := nodeHeader
	for i := 0; i < count; i++ {
		if off+2 > PageSize {
			return nil, errors.New("bplustree: corrupt internal key header")
		}
		kLen := int(binary.BigEndian.Uint16(buf[off : off+2]))
		off += 2
		if kLen+4 > PageSize-off {
			return nil, errors.New("bplustree: corrupt internal entry bounds")
		}
		keys = append(keys, string(buf[off:off+kLen]))
		off += kLen
		children = append(children, binary.BigEndian.Uint32(buf[off:off+4]))
		off += 4
	}
	return &internalNode{keys: keys, children: children}, nil
}

// ---------------------------------------------------------------------------
// LRU Buffer Pool Manager
// ---------------------------------------------------------------------------
type frame struct {
	pageID uint32
	data   [PageSize]byte
	dirty  bool
	pins   int
}

type bufferPool struct {
	file       *os.File
	cap        int
	lru        *list.List // front = most recently used
	frames     map[uint32]*list.Element
	nextPageID uint32
}

func newBufferPool(f *os.File, capacity int, nextPageID uint32) *bufferPool {
	if capacity < 4 {
		capacity = 4
	}
	return &bufferPool{
		file:       f,
		cap:        capacity,
		lru:        list.New(),
		frames:     make(map[uint32]*list.Element, capacity),
		nextPageID: nextPageID,
	}
}

func (bp *bufferPool) evictIfNeeded() error {
	for bp.lru.Len() >= bp.cap {
		evicted := false
		for el := bp.lru.Back(); el != nil; el = el.Prev() {
			fr := el.Value.(*frame)
			if fr.pins == 0 {
				if fr.dirty {
					if _, err := bp.file.WriteAt(fr.data[:], int64(fr.pageID)*PageSize); err != nil {
						return err
					}
					fr.dirty = false
				}
				bp.lru.Remove(el)
				delete(bp.frames, fr.pageID)
				evicted = true
				break
			}
		}
		if !evicted {
			return errors.New("bplustree: buffer pool exhausted by pinned pages")
		}
	}
	return nil
}

func (bp *bufferPool) fetch(pageID uint32) (*frame, error) {
	if el, ok := bp.frames[pageID]; ok {
		bp.lru.MoveToFront(el)
		fr := el.Value.(*frame)
		fr.pins++
		return fr, nil
	}
	if err := bp.evictIfNeeded(); err != nil {
		return nil, err
	}
	fr := &frame{pageID: pageID, pins: 1}
	if _, err := bp.file.ReadAt(fr.data[:], int64(pageID)*PageSize); err != nil {
		return nil, err
	}
	el := bp.lru.PushFront(fr)
	bp.frames[pageID] = el
	return fr, nil
}

func (bp *bufferPool) allocPage() (*frame, error) {
	if err := bp.evictIfNeeded(); err != nil {
		return nil, err
	}
	id := bp.nextPageID
	bp.nextPageID++
	fr := &frame{pageID: id, dirty: true, pins: 1}
	el := bp.lru.PushFront(fr)
	bp.frames[id] = el
	return fr, nil
}

func (bp *bufferPool) unpin(pageID uint32, dirty bool) {
	if el, ok := bp.frames[pageID]; ok {
		fr := el.Value.(*frame)
		if dirty {
			fr.dirty = true
		}
		if fr.pins > 0 {
			fr.pins--
		}
	}
}

func (bp *bufferPool) flushAll() error {
	for _, el := range bp.frames {
		fr := el.Value.(*frame)
		if fr.dirty {
			if _, err := bp.file.WriteAt(fr.data[:], int64(fr.pageID)*PageSize); err != nil {
				return err
			}
			fr.dirty = false
		}
	}
	return nil
}

// ---------------------------------------------------------------------------
// BPlusTree
// ---------------------------------------------------------------------------
type BPlusTree struct {
	mu         sync.RWMutex
	file       *os.File
	pool       *bufferPool
	rootPageID uint32
}

func (t *BPlusTree) writeHeader() error {
	var hdr [PageSize]byte
	binary.BigEndian.PutUint32(hdr[0:4], treeMagic)
	binary.BigEndian.PutUint32(hdr[4:8], t.rootPageID)
	binary.BigEndian.PutUint32(hdr[8:12], t.pool.nextPageID)
	_, err := t.file.WriteAt(hdr[:], 0)
	return err
}

// Open opens or initializes a B+Tree file at path with an LRU buffer pool of poolSize pages.
func Open(path string, poolSize int) (*BPlusTree, error) {
	f, err := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0o644)
	if err != nil {
		return nil, err
	}
	info, err := f.Stat()
	if err != nil {
		_ = f.Close()
		return nil, err
	}

	if info.Size() == 0 {
		pool := newBufferPool(f, poolSize, 1)
		rootFr, err := pool.allocPage() // Page 1
		if err != nil {
			_ = f.Close()
			return nil, err
		}
		buf, err := encodeLeaf(&leafNode{})
		if err != nil {
			_ = f.Close()
			return nil, err
		}
		rootFr.data = buf
		pool.unpin(rootFr.pageID, true)

		tree := &BPlusTree{file: f, pool: pool, rootPageID: rootFr.pageID}
		if err := tree.Flush(); err != nil {
			_ = f.Close()
			return nil, err
		}
		return tree, nil
	}

	if info.Size() < PageSize || info.Size()%PageSize != 0 {
		_ = f.Close()
		return nil, errors.New("bplustree: corrupt file size")
	}
	var hdr [PageSize]byte
	if _, err := f.ReadAt(hdr[:], 0); err != nil {
		_ = f.Close()
		return nil, err
	}
	if binary.BigEndian.Uint32(hdr[0:4]) != treeMagic {
		_ = f.Close()
		return nil, errors.New("bplustree: invalid header magic")
	}
	rootID := binary.BigEndian.Uint32(hdr[4:8])
	nextID := binary.BigEndian.Uint32(hdr[8:12])
	if rootID == 0 || rootID >= nextID {
		_ = f.Close()
		return nil, errors.New("bplustree: corrupt header page IDs")
	}
	return &BPlusTree{
		file:       f,
		pool:       newBufferPool(f, poolSize, nextID),
		rootPageID: rootID,
	}, nil
}

func findChildIndex(keys []string, key string) int {
	// First index i where keys[i] > key
	return sort.Search(len(keys), func(i int) bool {
		return keys[i] > key
	})
}

func (t *BPlusTree) findLeaf(key string) (uint32, error) {
	curID := t.rootPageID
	for {
		fr, err := t.pool.fetch(curID)
		if err != nil {
			return 0, err
		}
		pageType := fr.data[0]
		if pageType == pageLeaf {
			t.pool.unpin(curID, false)
			return curID, nil
		}
		in, err := decodeInternal(&fr.data)
		t.pool.unpin(curID, false)
		if err != nil {
			return 0, err
		}
		idx := findChildIndex(in.keys, key)
		curID = in.children[idx]
	}
}

// Get retrieves the value for key, or ErrKeyNotFound if absent.
func (t *BPlusTree) Get(key string) ([]byte, error) {
	// Take exclusive lock because LRU buffer pool fetch/unpin mutates list & pin state.
	t.mu.Lock()
	defer t.mu.Unlock()
	if t.file == nil {
		return nil, errTreeClosed
	}

	leafID, err := t.findLeaf(key)
	if err != nil {
		return nil, err
	}
	fr, err := t.pool.fetch(leafID)
	if err != nil {
		return nil, err
	}
	leaf, err := decodeLeaf(&fr.data)
	t.pool.unpin(leafID, false)
	if err != nil {
		return nil, err
	}

	idx := sort.Search(len(leaf.entries), func(i int) bool {
		return leaf.entries[i].Key >= key
	})
	if idx < len(leaf.entries) && leaf.entries[idx].Key == key {
		return bytes.Clone(leaf.entries[idx].Value), nil
	}
	return nil, ErrKeyNotFound
}

// Put inserts or updates key with value.
func (t *BPlusTree) Put(key string, value []byte) error {
	t.mu.Lock()
	defer t.mu.Unlock()
	if t.file == nil {
		return errTreeClosed
	}

	if len(key)+len(value)+16 > PageSize/2 {
		return errors.New("bplustree: entry exceeds maximum single-entry size")
	}

	sepKey, rightID, split, err := t.insertRecursive(t.rootPageID, key, bytes.Clone(value))
	if err != nil {
		return err
	}
	if split {
		newRootFr, err := t.pool.allocPage()
		if err != nil {
			return err
		}
		buf, err := encodeInternal(&internalNode{
			keys:     []string{sepKey},
			children: []uint32{t.rootPageID, rightID},
		})
		if err != nil {
			t.pool.unpin(newRootFr.pageID, false)
			return err
		}
		newRootFr.data = buf
		t.pool.unpin(newRootFr.pageID, true)
		t.rootPageID = newRootFr.pageID
	}
	return nil
}

func (t *BPlusTree) insertRecursive(pageID uint32, key string, val []byte) (string, uint32, bool, error) {
	fr, err := t.pool.fetch(pageID)
	if err != nil {
		return "", 0, false, err
	}
	pageType := fr.data[0]
	if pageType == pageLeaf {
		leaf, err := decodeLeaf(&fr.data)
		if err != nil {
			t.pool.unpin(pageID, false)
			return "", 0, false, err
		}

		idx := sort.Search(len(leaf.entries), func(i int) bool {
			return leaf.entries[i].Key >= key
		})
		if idx < len(leaf.entries) && leaf.entries[idx].Key == key {
			leaf.entries[idx].Value = val
		} else {
			leaf.entries = append(leaf.entries, Entry{})
			copy(leaf.entries[idx+1:], leaf.entries[idx:])
			leaf.entries[idx] = Entry{Key: key, Value: val}
		}

		if leafSize(leaf.entries) <= PageSize {
			buf, err := encodeLeaf(leaf)
			if err != nil {
				t.pool.unpin(pageID, false)
				return "", 0, false, err
			}
			fr.data = buf
			t.pool.unpin(pageID, true)
			return "", 0, false, nil
		}

		// Split leaf by cumulative encoded byte budget (~PageSize/2) and verify both fit BEFORE allocPage.
		mid := bestLeafSplit(leaf.entries)
		leftEntries := append([]Entry(nil), leaf.entries[:mid]...)
		rightEntries := append([]Entry(nil), leaf.entries[mid:]...)
		if leafSize(leftEntries) > PageSize || leafSize(rightEntries) > PageSize {
			t.pool.unpin(pageID, false)
			return "", 0, false, errors.New("bplustree: leaf split exceeds page size")
		}

		rightFr, err := t.pool.allocPage()
		if err != nil {
			t.pool.unpin(pageID, false)
			return "", 0, false, err
		}
		rightLeaf := &leafNode{entries: rightEntries, nextPage: leaf.nextPage}
		rightBuf, err := encodeLeaf(rightLeaf)
		if err != nil {
			t.pool.unpin(rightFr.pageID, false)
			t.pool.unpin(pageID, false)
			return "", 0, false, err
		}
		leftLeaf := &leafNode{entries: leftEntries, nextPage: rightFr.pageID}
		leftBuf, err := encodeLeaf(leftLeaf)
		if err != nil {
			t.pool.unpin(rightFr.pageID, false)
			t.pool.unpin(pageID, false)
			return "", 0, false, err
		}
		rightFr.data = rightBuf
		t.pool.unpin(rightFr.pageID, true)
		fr.data = leftBuf
		t.pool.unpin(pageID, true)
		return rightEntries[0].Key, rightFr.pageID, true, nil
	}

	// Internal node
	in, err := decodeInternal(&fr.data)
	if err != nil {
		t.pool.unpin(pageID, false)
		return "", 0, false, err
	}
	t.pool.unpin(pageID, false)

	childIdx := findChildIndex(in.keys, key)
	promotedKey, rightChild, split, err := t.insertRecursive(in.children[childIdx], key, val)
	if err != nil || !split {
		return "", 0, false, err
	}

	// Re-fetch internal page to apply split promotion
	fr, err = t.pool.fetch(pageID)
	if err != nil {
		return "", 0, false, err
	}
	in, err = decodeInternal(&fr.data)
	if err != nil {
		t.pool.unpin(pageID, false)
		return "", 0, false, err
	}

	in.keys = append(in.keys, "")
	copy(in.keys[childIdx+1:], in.keys[childIdx:])
	in.keys[childIdx] = promotedKey

	in.children = append(in.children, 0)
	copy(in.children[childIdx+2:], in.children[childIdx+1:])
	in.children[childIdx+1] = rightChild

	if internalSize(in.keys) <= PageSize {
		buf, err := encodeInternal(in)
		if err != nil {
			t.pool.unpin(pageID, false)
			return "", 0, false, err
		}
		fr.data = buf
		t.pool.unpin(pageID, true)
		return "", 0, false, nil
	}

	// Split internal node by cumulative encoded byte budget (~PageSize/2) BEFORE allocPage.
	mid := bestInternalSplit(in.keys)
	upKey := in.keys[mid]
	leftNode := &internalNode{
		keys:     append([]string(nil), in.keys[:mid]...),
		children: append([]uint32(nil), in.children[:mid+1]...),
	}
	rightNode := &internalNode{
		keys:     append([]string(nil), in.keys[mid+1:]...),
		children: append([]uint32(nil), in.children[mid+1:]...),
	}
	leftBuf, err := encodeInternal(leftNode)
	if err != nil {
		t.pool.unpin(pageID, false)
		return "", 0, false, err
	}
	rightBuf, err := encodeInternal(rightNode)
	if err != nil {
		t.pool.unpin(pageID, false)
		return "", 0, false, err
	}

	rightFr, err := t.pool.allocPage()
	if err != nil {
		t.pool.unpin(pageID, false)
		return "", 0, false, err
	}
	rightFr.data = rightBuf
	t.pool.unpin(rightFr.pageID, true)

	fr.data = leftBuf
	t.pool.unpin(pageID, true)
	return upKey, rightFr.pageID, true, nil
}

func bestLeafSplit(entries []Entry) int {
	bestMid := 1
	bestMax := PageSize * 4
	bestDiff := PageSize * 4
	for mid := 1; mid < len(entries); mid++ {
		leftSz := leafSize(entries[:mid])
		rightSz := leafSize(entries[mid:])
		maxSz := max(leftSz, rightSz)
		diff := leftSz - rightSz
		if diff < 0 {
			diff = -diff
		}
		if maxSz < bestMax || (maxSz == bestMax && diff < bestDiff) {
			bestMax = maxSz
			bestDiff = diff
			bestMid = mid
		}
	}
	return bestMid
}

func bestInternalSplit(keys []string) int {
	start, end := 1, len(keys)-1
	if len(keys) >= 3 {
		end = len(keys) - 1 // keep >= 1 key on right (mid <= len(keys)-2)
	}
	bestMid := start
	bestMax := PageSize * 4
	bestDiff := PageSize * 4
	for mid := start; mid < end; mid++ {
		leftSz := internalSize(keys[:mid])
		rightSz := internalSize(keys[mid+1:])
		maxSz := max(leftSz, rightSz)
		diff := leftSz - rightSz
		if diff < 0 {
			diff = -diff
		}
		if maxSz < bestMax || (maxSz == bestMax && diff < bestDiff) {
			bestMax = maxSz
			bestDiff = diff
			bestMid = mid
		}
	}
	return bestMid
}

// Delete removes key from the tree (no-op if absent).
func (t *BPlusTree) Delete(key string) error {
	t.mu.Lock()
	defer t.mu.Unlock()
	if t.file == nil {
		return errTreeClosed
	}

	leafID, err := t.findLeaf(key)
	if err != nil {
		return err
	}
	fr, err := t.pool.fetch(leafID)
	if err != nil {
		return err
	}
	leaf, err := decodeLeaf(&fr.data)
	if err != nil {
		t.pool.unpin(leafID, false)
		return err
	}

	idx := sort.Search(len(leaf.entries), func(i int) bool {
		return leaf.entries[i].Key >= key
	})
	if idx >= len(leaf.entries) || leaf.entries[idx].Key != key {
		t.pool.unpin(leafID, false)
		return nil
	}

	leaf.entries = append(leaf.entries[:idx], leaf.entries[idx+1:]...)
	buf, err := encodeLeaf(leaf)
	if err != nil {
		t.pool.unpin(leafID, false)
		return err
	}
	fr.data = buf
	t.pool.unpin(leafID, true)
	return nil
}

// Scan returns sorted entries with start <= key < end using leaf sibling pointers.
func (t *BPlusTree) Scan(start, end string) ([]Entry, error) {
	// Take exclusive lock because LRU buffer pool fetch/unpin mutates list & pin state.
	t.mu.Lock()
	defer t.mu.Unlock()
	if t.file == nil {
		return nil, errTreeClosed
	}

	if start >= end {
		return nil, nil
	}

	curID, err := t.findLeaf(start)
	if err != nil {
		return nil, err
	}

	var out []Entry
	for curID != 0 {
		fr, err := t.pool.fetch(curID)
		if err != nil {
			return nil, err
		}
		leaf, err := decodeLeaf(&fr.data)
		t.pool.unpin(curID, false)
		if err != nil {
			return nil, err
		}

		for _, e := range leaf.entries {
			if e.Key < start {
				continue
			}
			if e.Key >= end {
				return out, nil
			}
			out = append(out, Entry{Key: e.Key, Value: bytes.Clone(e.Value)})
		}
		curID = leaf.nextPage
	}
	return out, nil
}

// Flush writes all dirty buffer-pool pages and the header to disk and syncs.
func (t *BPlusTree) Flush() error {
	t.mu.Lock()
	defer t.mu.Unlock()
	if t.file == nil {
		return errTreeClosed
	}
	return t.flushLocked()
}

func (t *BPlusTree) flushLocked() error {
	if err := t.pool.flushAll(); err != nil {
		return err
	}
	if err := t.writeHeader(); err != nil {
		return err
	}
	return t.file.Sync()
}

// Close flushes dirty pages and closes the underlying file.
func (t *BPlusTree) Close() error {
	t.mu.Lock()
	defer t.mu.Unlock()

	if t.file == nil {
		return nil
	}
	flushErr := t.flushLocked()
	closeErr := t.file.Close()
	t.file = nil
	if flushErr != nil {
		return flushErr
	}
	return closeErr
}
