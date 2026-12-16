package lsm

import "errors"

// ErrKeyNotFound is returned when a key does not exist or has been deleted.
var ErrKeyNotFound = errors.New("key not found")

var errNotImplemented = errors.New("TODO: not implemented")

// Options configures memtable flush and L0 compaction thresholds.
type Options struct {
	MemtableLimit int // Flush memtable to L0 SSTable after this many entries (default 64).
	Level0Trigger int // Trigger compaction when L0 SSTable count reaches this threshold (default 4).
}

// Entry is a single key-value pair returned by Scan.
type Entry struct {
	Key   string
	Value []byte
}

// DB is a sorted Log-Structured Merge-Tree storage engine.
type DB struct{}

// Open opens or creates an LSM-Tree database in dir.
func Open(dir string, opts Options) (*DB, error) {
	return nil, errNotImplemented
}

// Put writes or updates key with value.
func (db *DB) Put(key string, value []byte) error {
	return errNotImplemented
}

// Get retrieves value for key, or ErrKeyNotFound if absent/tombstoned.
func (db *DB) Get(key string) ([]byte, error) {
	return nil, errNotImplemented
}

// Delete inserts a tombstone for key.
func (db *DB) Delete(key string) error {
	return errNotImplemented
}

// Scan returns sorted live entries with start <= key < end.
func (db *DB) Scan(start, end string) ([]Entry, error) {
	return nil, errNotImplemented
}

// Compact merges all SSTables into a single clean L1 SSTable.
func (db *DB) Compact() error {
	return errNotImplemented
}

// SSTableCount returns the total number of on-disk SSTables.
func (db *DB) SSTableCount() int {
	return 0
}

// Close flushes WAL/handles and closes the database.
func (db *DB) Close() error {
	return errNotImplemented
}
