package wal

import (
	"errors"
	"os"
	"sync"
)

// ErrNotImplemented is returned by unimplemented starter methods.
var ErrNotImplemented = errors.New("TODO: not implemented")

// WAL is a crash-safe, append-only Write-Ahead Log.
type WAL struct {
	mu   sync.Mutex
	file *os.File
}

// Open opens or creates a WAL file at path.
func Open(path string) (*WAL, error) {
	return nil, ErrNotImplemented
}

// Append writes a framed, CRC32-checksummed record to disk and fsyncs it.
// Returns the byte offset where this record begins.
func (w *WAL) Append(payload []byte) (int64, error) {
	return 0, ErrNotImplemented
}

// Recover replays all valid records from the start of the WAL.
// If a torn write or checksum mismatch is found at the tail, Recover truncates
// the file back to the end of the last valid record and positions the cursor there.
func (w *WAL) Recover() ([][]byte, error) {
	return nil, ErrNotImplemented
}

// Close syncs and closes the underlying WAL file.
func (w *WAL) Close() error {
	return ErrNotImplemented
}
