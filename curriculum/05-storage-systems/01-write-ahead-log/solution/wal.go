package wal

import (
	"encoding/binary"
	"errors"
	"hash/crc32"
	"io"
	"os"
	"sync"
)

const headerSize = 8

// WAL is a crash-safe, append-only Write-Ahead Log.
type WAL struct {
	mu   sync.Mutex
	file *os.File
}

// Open opens or creates a WAL file at path.
func Open(path string) (*WAL, error) {
	f, err := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0o644)
	if err != nil {
		return nil, err
	}
	if _, err := f.Seek(0, io.SeekEnd); err != nil {
		_ = f.Close()
		return nil, err
	}
	return &WAL{file: f}, nil
}

// Append writes a framed, CRC32-checksummed record to disk and fsyncs it.
func (w *WAL) Append(payload []byte) (int64, error) {
	w.mu.Lock()
	defer w.mu.Unlock()

	offset, err := w.file.Seek(0, io.SeekEnd)
	if err != nil {
		return 0, err
	}

	frame := make([]byte, headerSize+len(payload))
	binary.BigEndian.PutUint32(frame[0:4], uint32(len(payload)))
	binary.BigEndian.PutUint32(frame[4:8], crc32.ChecksumIEEE(payload))
	copy(frame[headerSize:], payload)

	if _, err := w.file.Write(frame); err != nil {
		return 0, err
	}
	if err := w.file.Sync(); err != nil {
		return 0, err
	}
	return offset, nil
}

// Recover replays all valid records from offset 0 and truncates any corrupt tail.
func (w *WAL) Recover() ([][]byte, error) {
	w.mu.Lock()
	defer w.mu.Unlock()

	if _, err := w.file.Seek(0, io.SeekStart); err != nil {
		return nil, err
	}

	var records [][]byte
	var validOffset int64
	var header [headerSize]byte

	for {
		_, err := io.ReadFull(w.file, header[:])
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			// Torn header at tail
			break
		}

		length := binary.BigEndian.Uint32(header[0:4])
		expectedCRC := binary.BigEndian.Uint32(header[4:8])

		payload := make([]byte, length)
		if _, err := io.ReadFull(w.file, payload); err != nil {
			// Torn payload at tail
			break
		}

		if crc32.ChecksumIEEE(payload) != expectedCRC {
			// Corrupted payload or header
			break
		}

		records = append(records, payload)
		validOffset += int64(headerSize) + int64(length)
	}

	if err := w.file.Truncate(validOffset); err != nil {
		return nil, err
	}
	if _, err := w.file.Seek(validOffset, io.SeekStart); err != nil {
		return nil, err
	}
	return records, nil
}

// Close syncs and closes the underlying WAL file.
func (w *WAL) Close() error {
	w.mu.Lock()
	defer w.mu.Unlock()

	if w.file == nil {
		return nil
	}
	syncErr := w.file.Sync()
	closeErr := w.file.Close()
	w.file = nil
	if syncErr != nil {
		return syncErr
	}
	return closeErr
}
