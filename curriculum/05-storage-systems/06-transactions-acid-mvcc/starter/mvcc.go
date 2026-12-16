package mvcc

import (
	"errors"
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
	return "Unknown"
}

// Sentinel errors returned by Commit.
var (
	ErrNotImplemented       = errors.New("TODO: not implemented")
	ErrConflict             = errors.New("mvcc: write-write conflict (first committer wins)")
	ErrSerializationFailure = errors.New("mvcc: serialization failure (SSI cycle)")
	ErrTxnDone              = errors.New("mvcc: transaction already finished")
	ErrReadOnly             = errors.New("mvcc: write attempted on a read-only transaction")
)

// Version is one committed entry in a key's version chain.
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
	id       uint64
	snapshot uint64
	commitTS uint64
	readSet  map[string]struct{}
	writeSet map[string]struct{}
}

// Store is an in-memory MVCC key-value store.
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

// Version returns the current last commit timestamp.
func (s *Store) Version() uint64 {
	return 0
}

// Begin starts a writable transaction. TODO: snapshot = current nextTS.
func (s *Store) Begin(level IsolationLevel) *Txn {
	return &Txn{
		store:     s,
		isolation: level,
		writes:    make(map[string]*writeEnt),
		readSet:   make(map[string]struct{}),
	}
}

// BeginReadOnly starts a read-only transaction. TODO: mark it read-only.
func (s *Store) BeginReadOnly() *Txn {
	return s.Begin(SnapshotIsolation)
}

// BeginReadOnlyWithLevel starts a read-only transaction at the specified isolation level.
func (s *Store) BeginReadOnlyWithLevel(level IsolationLevel) *Txn {
	return s.Begin(level)
}

// GetLatest reads key at the latest committed version. TODO: implement.
func (s *Store) GetLatest(key string) ([]byte, bool) {
	return nil, false
}

// VersionCount returns the number of versions retained for key. TODO: implement.
func (s *Store) VersionCount(key string) int {
	return 0
}

// CollectGarbage reclaims versions below watermark. TODO: implement.
func (s *Store) CollectGarbage(watermark uint64) {
}

// Txn is a single MVCC transaction.
type Txn struct {
	store       *Store
	id          uint64
	snapshot    uint64
	isolation   IsolationLevel
	writes      map[string]*writeEnt
	readSet     map[string]struct{}
	done        bool
	readOnly    bool
	roViolation bool
}

// Get returns the value visible to this transaction. TODO: implement.
func (t *Txn) Get(key string) ([]byte, bool) {
	return nil, false
}

// Scan returns visible pairs under prefix, sorted by key. TODO: implement.
func (t *Txn) Scan(prefix string) []KeyValue {
	return nil
}

// Put buffers a write. TODO: implement.
func (t *Txn) Put(key string, value []byte) {
}

// Delete buffers a tombstone. TODO: implement.
func (t *Txn) Delete(key string) {
}

// Commit validates and applies the transaction. TODO: implement.
func (t *Txn) Commit() error {
	return ErrNotImplemented
}

// Rollback discards buffered writes. TODO: implement.
func (t *Txn) Rollback() {
}

// Abort is an alias for Rollback.
func (t *Txn) Abort() { t.Rollback() }
