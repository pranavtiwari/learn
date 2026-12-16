package bplustree

import "errors"

// PageSize is the fixed on-disk page size (4 KB).
const PageSize = 4096

// ErrKeyNotFound is returned when a key does not exist in the B+Tree.
var ErrKeyNotFound = errors.New("key not found")

var errNotImplemented = errors.New("TODO: not implemented")

// Entry represents a key-value pair stored in the B+Tree.
type Entry struct {
	Key   string
	Value []byte
}

// BPlusTree is a persistent, page-backed B+Tree index with an LRU buffer pool.
type BPlusTree struct{}

// Open opens or initializes a B+Tree file at path with an LRU buffer pool of poolSize pages.
func Open(path string, poolSize int) (*BPlusTree, error) {
	return nil, errNotImplemented
}

// Put inserts or updates key with value.
func (t *BPlusTree) Put(key string, value []byte) error {
	return errNotImplemented
}

// Get retrieves the value for key, or ErrKeyNotFound if absent.
func (t *BPlusTree) Get(key string) ([]byte, error) {
	return nil, errNotImplemented
}

// Delete removes key from the tree (no-op if absent).
func (t *BPlusTree) Delete(key string) error {
	return errNotImplemented
}

// Scan returns sorted entries with start <= key < end using leaf sibling pointers.
func (t *BPlusTree) Scan(start, end string) ([]Entry, error) {
	return nil, errNotImplemented
}

// Flush writes all dirty buffer-pool pages and the header to disk and syncs.
func (t *BPlusTree) Flush() error {
	return errNotImplemented
}

// Close flushes dirty pages and closes the underlying file.
func (t *BPlusTree) Close() error {
	return errNotImplemented
}
