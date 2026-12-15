package bitcask

import (
	"errors"
	"os"
	"sync"
)

// ErrKeyNotFound is returned when a key does not exist in the store.
var ErrKeyNotFound = errors.New("key not found")

var errNotImplemented = errors.New("TODO: not implemented")

type dirEntry struct {
	offset int64
	size   int64
}

// DB is a Bitcask-style log-structured key-value store.
type DB struct {
	mu      sync.RWMutex
	dir     string
	logPath string
	file    *os.File
	keyDir  map[string]dirEntry
}

// Open opens or creates a Bitcask database in directory `dir`.
func Open(dir string) (*DB, error) {
	return nil, errNotImplemented
}

// Put stores or updates `key` with `value`.
func (db *DB) Put(key string, value []byte) error {
	return errNotImplemented
}

// Get retrieves the value for `key`, or ErrKeyNotFound if absent.
func (db *DB) Get(key string) ([]byte, error) {
	return nil, errNotImplemented
}

// Delete removes `key` by appending a tombstone (no-op if key is absent).
func (db *DB) Delete(key string) error {
	return errNotImplemented
}

// Compact rewrites only live keys into a fresh log file and atomically swaps it in.
func (db *DB) Compact() error {
	return errNotImplemented
}

// Keys returns all live keys in sorted order.
func (db *DB) Keys() []string {
	return nil
}

// Close syncs and closes the database file.
func (db *DB) Close() error {
	return errNotImplemented
}
