package mvcc

import (
	"errors"
	"sort"
	"strings"
	"sync"
)

// IsolationLevel selects the conflict-detection strategy for a transaction.
type IsolationLevel int

const (
	// SnapshotIsolation gives a stable snapshot and first-committer-wins
	// write-write conflict detection. It permits write skew.
	SnapshotIsolation IsolationLevel = iota
	// Serializable adds SSI rw-antidependency cycle detection on top of
	// SnapshotIsolation.
	Serializable
)

// String returns a human-readable name for the isolation level.
func (l IsolationLevel) String() string {
	switch l {
	case SnapshotIsolation:
		return "SnapshotIsolation"
	case Serializable:
		return "Serializable"
	default:
		return "Unknown"
	}
}

// Sentinel errors returned by Commit.
var (
	ErrNotImplemented       = errors.New("TODO: not implemented")
	ErrConflict             = errors.New("mvcc: write-write conflict (first committer wins)")
	ErrSerializationFailure = errors.New("mvcc: serialization failure (SSI cycle)")
	ErrTxnDone              = errors.New("mvcc: transaction already finished")
	ErrReadOnly             = errors.New("mvcc: write attempted on a read-only transaction")
)

// Version is one committed entry in a key's version chain. Chains are kept
// sorted by CommitTS ascending.
type Version struct {
	Value    []byte
	Deleted  bool
	CommitTS uint64
	WriterID uint64
}

// KeyValue is one row returned by Txn.Scan.
type KeyValue struct {
	Key   string
	Value []byte
}

type writeEnt struct {
	value   []byte
	deleted bool
}

type txnInfo struct {
	id           uint64
	snapshot     uint64
	commitTS     uint64
	readSet      map[string]struct{}
	readPrefixes []string
	writeSet     map[string]struct{}
}

func (ti *txnInfo) wrote(key string) bool {
	_, ok := ti.writeSet[key]
	return ok
}

func (ti *txnInfo) read(key string) bool {
	if _, ok := ti.readSet[key]; ok {
		return true
	}
	for _, p := range ti.readPrefixes {
		if strings.HasPrefix(key, p) {
			return true
		}
	}
	return false
}

// Store is an in-memory MVCC key-value store. All methods are safe for
// concurrent use.
type Store struct {
	mu             sync.Mutex
	versions       map[string][]Version
	nextTS         uint64
	nextTxnID      uint64
	committedTxns  map[uint64]*txnInfo
	antidependency map[uint64]map[uint64]bool
}

// NewStore returns an empty Store whose last commit timestamp is 0.
func NewStore() *Store {
	return &Store{
		versions:       make(map[string][]Version),
		committedTxns:  make(map[uint64]*txnInfo),
		antidependency: make(map[uint64]map[uint64]bool),
	}
}

// Version returns the current last commit timestamp (0 for an empty store).
func (s *Store) Version() uint64 {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.nextTS
}

// Begin starts a writable transaction whose snapshot is the store's current
// commit counter.
func (s *Store) Begin(level IsolationLevel) *Txn {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.nextTxnID++
	return &Txn{
		store:     s,
		id:        s.nextTxnID,
		snapshot:  s.nextTS,
		isolation: level,
		writes:    make(map[string]*writeEnt),
		readSet:   make(map[string]struct{}),
		readFrom:  make(map[uint64]struct{}),
	}
}

// BeginReadOnly starts a read-only transaction on a SnapshotIsolation
// snapshot. Put/Delete flag a violation and Commit reports ErrReadOnly.
func (s *Store) BeginReadOnly() *Txn {
	return s.BeginReadOnlyWithLevel(SnapshotIsolation)
}

// BeginReadOnlyWithLevel starts a read-only transaction at the given isolation level.
func (s *Store) BeginReadOnlyWithLevel(level IsolationLevel) *Txn {
	t := s.Begin(level)
	s.mu.Lock()
	t.readOnly = true
	s.mu.Unlock()
	return t
}

// visibleAt returns the newest version in chain with CommitTS <= snapshot.
func visibleAt(chain []Version, snapshot uint64) (Version, bool) {
	for i := len(chain) - 1; i >= 0; i-- {
		if chain[i].CommitTS <= snapshot {
			return chain[i], true
		}
	}
	return Version{}, false
}

func copyBytes(b []byte) []byte {
	if b == nil {
		return nil
	}
	out := make([]byte, len(b))
	copy(out, b)
	return out
}

// GetLatest reads key at the latest committed version.
func (s *Store) GetLatest(key string) ([]byte, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	v, ok := visibleAt(s.versions[key], s.nextTS)
	if !ok || v.Deleted {
		return nil, false
	}
	return copyBytes(v.Value), true
}

// VersionCount returns the number of committed versions retained for key.
func (s *Store) VersionCount(key string) int {
	s.mu.Lock()
	defer s.mu.Unlock()
	return len(s.versions[key])
}

// CollectGarbage drops, per key, every version with CommitTS <= watermark
// except the newest such version. The watermark should be the oldest
// snapshot still needed by an active transaction; snapshots >= watermark
// keep reading correctly afterwards.
func (s *Store) CollectGarbage(watermark uint64) {
	s.mu.Lock()
	defer s.mu.Unlock()
	for key, chain := range s.versions {
		idx := -1
		for i := len(chain) - 1; i >= 0; i-- {
			if chain[i].CommitTS <= watermark {
				idx = i
				break
			}
		}
		if idx > 0 {
			s.versions[key] = chain[idx:]
		}
	}
	// Prune SSI history for transactions committed strictly before watermark,
	// since no active transaction has snapshot < watermark.
	var pruned []uint64
	for id, info := range s.committedTxns {
		if info.commitTS < watermark {
			pruned = append(pruned, id)
		}
	}
	for _, id := range pruned {
		delete(s.committedTxns, id)
		delete(s.antidependency, id)
	}
	if len(pruned) > 0 {
		prunedSet := make(map[uint64]bool, len(pruned))
		for _, id := range pruned {
			prunedSet[id] = true
		}
		for from, tos := range s.antidependency {
			for to := range tos {
				if prunedSet[to] {
					delete(tos, to)
				}
			}
			if len(tos) == 0 {
				delete(s.antidependency, from)
			}
		}
	}
}

// Txn is a single MVCC transaction. It is not safe for concurrent use by
// multiple goroutines, but the Store it belongs to is.
type Txn struct {
	store     *Store
	id        uint64
	snapshot  uint64
	isolation IsolationLevel
	writes       map[string]*writeEnt
	readSet      map[string]struct{}
	readPrefixes []string
	readFrom     map[uint64]struct{}
	done      bool
	readOnly  bool
	// roViolation is set by Put/Delete on a read-only transaction.
	roViolation bool
}

// Get returns the value for key as seen by this transaction: its own
// buffered write if present, else the newest version visible in its
// snapshot. Snapshot reads are recorded in the read set.
func (t *Txn) Get(key string) ([]byte, bool) {
	s := t.store
	s.mu.Lock()
	defer s.mu.Unlock()
	if t.done {
		return nil, false
	}
	if w, ok := t.writes[key]; ok {
		if w.deleted {
			return nil, false
		}
		return copyBytes(w.value), true
	}
	t.readSet[key] = struct{}{}
	v, ok := visibleAt(s.versions[key], t.snapshot)
	if !ok {
		return nil, false
	}
	if v.WriterID != 0 {
		t.readFrom[v.WriterID] = struct{}{}
	}
	if v.Deleted {
		return nil, false
	}
	return copyBytes(v.Value), true
}

// Scan returns all key/value pairs with the given prefix visible to this
// transaction (snapshot merged with own writes), sorted by key.
func (t *Txn) Scan(prefix string) []KeyValue {
	s := t.store
	s.mu.Lock()
	defer s.mu.Unlock()
	if t.done {
		return nil
	}
	t.readPrefixes = append(t.readPrefixes, prefix)
	merged := make(map[string][]byte)
	for key, chain := range s.versions {
		if len(key) < len(prefix) || key[:len(prefix)] != prefix {
			continue
		}
		t.readSet[key] = struct{}{}
		v, ok := visibleAt(chain, t.snapshot)
		if !ok {
			continue
		}
		if v.WriterID != 0 {
			t.readFrom[v.WriterID] = struct{}{}
		}
		if v.Deleted {
			continue
		}
		merged[key] = copyBytes(v.Value)
	}
	for key, w := range t.writes {
		if len(key) < len(prefix) || key[:len(prefix)] != prefix {
			continue
		}
		if w.deleted {
			delete(merged, key)
		} else {
			merged[key] = copyBytes(w.value)
		}
	}
	keys := make([]string, 0, len(merged))
	for k := range merged {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	out := make([]KeyValue, 0, len(keys))
	for _, k := range keys {
		out = append(out, KeyValue{Key: k, Value: merged[k]})
	}
	return out
}

// Put buffers a write of value to key (the value is copied). On a read-only
// transaction it is a no-op that flags a violation.
func (t *Txn) Put(key string, value []byte) {
	s := t.store
	s.mu.Lock()
	defer s.mu.Unlock()
	if t.done {
		return
	}
	if t.readOnly {
		t.roViolation = true
		return
	}
	t.writes[key] = &writeEnt{value: copyBytes(value)}
}

// Delete buffers a tombstone for key. On a read-only transaction it is a
// no-op that flags a violation.
func (t *Txn) Delete(key string) {
	s := t.store
	s.mu.Lock()
	defer s.mu.Unlock()
	if t.done {
		return
	}
	if t.readOnly {
		t.roViolation = true
		return
	}
	t.writes[key] = &writeEnt{deleted: true}
}

func addEdge(graph map[uint64]map[uint64]bool, from, to uint64) {
	if graph[from] == nil {
		graph[from] = make(map[uint64]bool)
	}
	graph[from][to] = true
	if graph[to] == nil {
		graph[to] = make(map[uint64]bool)
	}
}

func copyGraph(graph map[uint64]map[uint64]bool) map[uint64]map[uint64]bool {
	out := make(map[uint64]map[uint64]bool, len(graph))
	for from, tos := range graph {
		m := make(map[uint64]bool, len(tos))
		for to := range tos {
			m[to] = true
		}
		out[from] = m
	}
	return out
}

// cycleThroughSelf reports whether following outgoing edges from self can
// reach self again.
func cycleThroughSelf(graph map[uint64]map[uint64]bool, self uint64) bool {
	visited := make(map[uint64]bool)
	stack := make([]uint64, 0)
	for to := range graph[self] {
		stack = append(stack, to)
	}
	for len(stack) > 0 {
		n := stack[len(stack)-1]
		stack = stack[:len(stack)-1]
		if n == self {
			return true
		}
		if visited[n] {
			continue
		}
		visited[n] = true
		for to := range graph[n] {
			if !visited[to] {
				stack = append(stack, to)
			}
		}
	}
	return false
}

func (t *Txn) checkSSILocked() (map[uint64]map[uint64]bool, error) {
	s := t.store
	candidate := copyGraph(s.antidependency)
	// wr dependencies: self read a version written by wid.
	for wid := range t.readFrom {
		if wid != t.id {
			addEdge(candidate, wid, t.id)
		}
	}
	// ww dependencies: overwriting a key whose latest version was written by wid.
	for key := range t.writes {
		chain := s.versions[key]
		if len(chain) == 0 {
			continue
		}
		wid := chain[len(chain)-1].WriterID
		if wid != 0 && wid != t.id {
			addEdge(candidate, wid, t.id)
		}
	}
	// Outgoing rw edges: self read a key (or scanned a prefix) a later-committed writer rewrote.
	for _, info := range s.committedTxns {
		if info.id == t.id || info.commitTS <= t.snapshot {
			continue
		}
		conflict := false
		for key := range t.readSet {
			if info.wrote(key) {
				conflict = true
				break
			}
		}
		if !conflict {
			for _, p := range t.readPrefixes {
				for wk := range info.writeSet {
					if strings.HasPrefix(wk, p) {
						conflict = true
						break
					}
				}
				if conflict {
					break
				}
			}
		}
		if conflict {
			addEdge(candidate, t.id, info.id)
		}
	}
	// Inbound rw edges: a committed reader read a key self writes.
	for key := range t.writes {
		for _, info := range s.committedTxns {
			if info.id == t.id {
				continue
			}
			if info.read(key) {
				addEdge(candidate, info.id, t.id)
			}
		}
	}
	if cycleThroughSelf(candidate, t.id) {
		return nil, ErrSerializationFailure
	}
	return candidate, nil
}

func (t *Txn) registerLocked(commitTS uint64, graph map[uint64]map[uint64]bool) {
	s := t.store
	info := &txnInfo{
		id:           t.id,
		snapshot:     t.snapshot,
		commitTS:     commitTS,
		readSet:      make(map[string]struct{}, len(t.readSet)),
		readPrefixes: append([]string(nil), t.readPrefixes...),
		writeSet:     make(map[string]struct{}, len(t.writes)),
	}
	for k := range t.readSet {
		info.readSet[k] = struct{}{}
	}
	for k := range t.writes {
		info.writeSet[k] = struct{}{}
	}
	s.committedTxns[t.id] = info
	if graph != nil {
		s.antidependency = graph
	}
}

// Commit validates and applies the transaction.
//
// Order of checks: ErrTxnDone if already finished; ErrReadOnly if a
// read-only transaction attempted a write; read-only/empty commits succeed
// without advancing the commit counter; write-write first-committer-wins
// (ErrConflict); for Serializable, SSI cycle detection over a copy of the
// rw-antidependency graph (ErrSerializationFailure). On any failure nothing
// is applied and the graph is unchanged.
//
// SSI bookkeeping (txnInfo records and antidependency edges) is maintained
// only for transactions committing at Serializable level: a store that
// needs the guarantee should run its transactions at Serializable.
func (t *Txn) Commit() error {
	s := t.store
	s.mu.Lock()
	defer s.mu.Unlock()

	if t.done {
		return ErrTxnDone
	}
	t.done = true

	if t.readOnly {
		if t.roViolation {
			return ErrReadOnly
		}
		if t.isolation == Serializable {
			candidate, err := t.checkSSILocked()
			if err != nil {
				return err
			}
			t.registerLocked(t.snapshot, candidate)
		}
		return nil
	}

	if len(t.writes) == 0 {
		if t.isolation == Serializable {
			candidate, err := t.checkSSILocked()
			if err != nil {
				return err
			}
			t.registerLocked(t.snapshot, candidate)
		}
		return nil
	}

	// Write-write conflict: first committer wins.
	for key := range t.writes {
		chain := s.versions[key]
		if len(chain) > 0 && chain[len(chain)-1].CommitTS > t.snapshot {
			return ErrConflict
		}
	}

	// SSI check on a copy of the graph (tracks wr + rw cycles, incl. read-only txns).
	var candidate map[uint64]map[uint64]bool
	if t.isolation == Serializable {
		var err error
		candidate, err = t.checkSSILocked()
		if err != nil {
			return err
		}
	}

	// Apply writes in sorted-key order under a fresh commit timestamp.
	s.nextTS++
	commitTS := s.nextTS
	keys := make([]string, 0, len(t.writes))
	for k := range t.writes {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	for _, key := range keys {
		w := t.writes[key]
		s.versions[key] = append(s.versions[key], Version{
			Value:    copyBytes(w.value),
			Deleted:  w.deleted,
			CommitTS: commitTS,
			WriterID: t.id,
		})
	}
	if t.isolation == Serializable {
		t.registerLocked(commitTS, candidate)
	}
	return nil
}

// Rollback discards the transaction's buffered writes and finishes it.
func (t *Txn) Rollback() {
	s := t.store
	s.mu.Lock()
	defer s.mu.Unlock()
	t.done = true
	t.writes = make(map[string]*writeEnt)
}

// Abort is an alias for Rollback.
func (t *Txn) Abort() { t.Rollback() }
