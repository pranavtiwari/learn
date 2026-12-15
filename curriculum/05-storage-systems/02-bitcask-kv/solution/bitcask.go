package bitcask

import (
	"encoding/binary"
	"errors"
	"hash/crc32"
	"io"
	"os"
	"path/filepath"
	"slices"
	"sync"
)

const (
	headerSize        = 13 // 4B CRC32 + 1B Flags + 4B KeyLen + 4B ValLen
	flagPut      byte = 0
	flagDelete   byte = 1
	logFileName       = "data.log"
	compactName       = "data.log.compact"
)

// ErrKeyNotFound is returned when a key does not exist in the store.
var ErrKeyNotFound = errors.New("key not found")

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

func encodeRecord(flags byte, key string, value []byte) []byte {
	kLen := len(key)
	vLen := len(value)
	buf := make([]byte, headerSize+kLen+vLen)
	buf[4] = flags
	binary.BigEndian.PutUint32(buf[5:9], uint32(kLen))
	binary.BigEndian.PutUint32(buf[9:13], uint32(vLen))
	copy(buf[headerSize:headerSize+kLen], key)
	copy(buf[headerSize+kLen:], value)
	crc := crc32.ChecksumIEEE(buf[4:])
	binary.BigEndian.PutUint32(buf[0:4], crc)
	return buf
}

// Open opens or creates a Bitcask database in directory `dir`.
func Open(dir string) (*DB, error) {
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return nil, err
	}
	logPath := filepath.Join(dir, logFileName)
	f, err := os.OpenFile(logPath, os.O_CREATE|os.O_RDWR, 0o644)
	if err != nil {
		return nil, err
	}

	db := &DB{
		dir:     dir,
		logPath: logPath,
		file:    f,
		keyDir:  make(map[string]dirEntry),
	}
	if err := db.replay(); err != nil {
		_ = f.Close()
		return nil, err
	}
	return db, nil
}

func (db *DB) replay() error {
	if _, err := db.file.Seek(0, io.SeekStart); err != nil {
		return err
	}

	var offset int64
	var header [headerSize]byte

	for {
		_, err := io.ReadFull(db.file, header[:])
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			// Torn header at tail
			break
		}

		expectedCRC := binary.BigEndian.Uint32(header[0:4])
		flags := header[4]
		kLen := binary.BigEndian.Uint32(header[5:9])
		vLen := binary.BigEndian.Uint32(header[9:13])

		body := make([]byte, kLen+vLen)
		if _, err := io.ReadFull(db.file, body); err != nil {
			// Torn body at tail
			break
		}

		h := crc32.NewIEEE()
		_, _ = h.Write(header[4:])
		_, _ = h.Write(body)
		if h.Sum32() != expectedCRC {
			// Corrupted record
			break
		}

		recSize := int64(headerSize) + int64(kLen) + int64(vLen)
		key := string(body[:kLen])

		switch flags {
		case flagPut:
			db.keyDir[key] = dirEntry{offset: offset, size: recSize}
		case flagDelete:
			delete(db.keyDir, key)
		default:
			// Unknown flag -> treat as corrupt tail
			goto truncate
		}
		offset += recSize
	}

truncate:
	if err := db.file.Truncate(offset); err != nil {
		return err
	}
	_, err := db.file.Seek(offset, io.SeekStart)
	return err
}

func (db *DB) appendRecord(flags byte, key string, value []byte) (dirEntry, error) {
	offset, err := db.file.Seek(0, io.SeekEnd)
	if err != nil {
		return dirEntry{}, err
	}
	rec := encodeRecord(flags, key, value)
	if _, err := db.file.Write(rec); err != nil {
		return dirEntry{}, err
	}
	if err := db.file.Sync(); err != nil {
		return dirEntry{}, err
	}
	return dirEntry{offset: offset, size: int64(len(rec))}, nil
}

// Put stores or updates `key` with `value`.
func (db *DB) Put(key string, value []byte) error {
	db.mu.Lock()
	defer db.mu.Unlock()

	entry, err := db.appendRecord(flagPut, key, value)
	if err != nil {
		return err
	}
	db.keyDir[key] = entry
	return nil
}

func (db *DB) readEntryValue(entry dirEntry) ([]byte, error) {
	buf := make([]byte, entry.size)
	if _, err := db.file.ReadAt(buf, entry.offset); err != nil {
		return nil, err
	}
	expectedCRC := binary.BigEndian.Uint32(buf[0:4])
	if crc32.ChecksumIEEE(buf[4:]) != expectedCRC {
		return nil, errors.New("bitcask: CRC mismatch on read")
	}
	kLen := binary.BigEndian.Uint32(buf[5:9])
	vLen := binary.BigEndian.Uint32(buf[9:13])
	valStart := headerSize + int(kLen)
	out := make([]byte, vLen)
	copy(out, buf[valStart:valStart+int(vLen)])
	return out, nil
}

// Get retrieves the value for `key`, or ErrKeyNotFound if absent.
func (db *DB) Get(key string) ([]byte, error) {
	db.mu.RLock()
	defer db.mu.RUnlock()

	entry, ok := db.keyDir[key]
	if !ok {
		return nil, ErrKeyNotFound
	}
	return db.readEntryValue(entry)
}

// Delete removes `key` by appending a tombstone.
func (db *DB) Delete(key string) error {
	db.mu.Lock()
	defer db.mu.Unlock()

	if _, ok := db.keyDir[key]; !ok {
		return nil
	}
	if _, err := db.appendRecord(flagDelete, key, nil); err != nil {
		return err
	}
	delete(db.keyDir, key)
	return nil
}

// Compact rewrites only live keys into a fresh log file and atomically swaps it in.
func (db *DB) Compact() error {
	db.mu.Lock()
	defer db.mu.Unlock()

	tmpPath := filepath.Join(db.dir, compactName)
	tmpFile, err := os.OpenFile(tmpPath, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o644)
	if err != nil {
		return err
	}

	cleanupTmp := func() {
		_ = tmpFile.Close()
		_ = os.Remove(tmpPath)
	}

	newDir := make(map[string]dirEntry, len(db.keyDir))
	var offset int64
	for key, oldEntry := range db.keyDir {
		val, err := db.readEntryValue(oldEntry)
		if err != nil {
			cleanupTmp()
			return err
		}
		rec := encodeRecord(flagPut, key, val)
		if _, err := tmpFile.Write(rec); err != nil {
			cleanupTmp()
			return err
		}
		recSize := int64(len(rec))
		newDir[key] = dirEntry{offset: offset, size: recSize}
		offset += recSize
	}

	if err := tmpFile.Sync(); err != nil {
		cleanupTmp()
		return err
	}
	if err := tmpFile.Close(); err != nil {
		_ = os.Remove(tmpPath)
		return err
	}
	if err := db.file.Close(); err != nil {
		_ = os.Remove(tmpPath)
		return err
	}
	if err := os.Rename(tmpPath, db.logPath); err != nil {
		return err
	}

	reopened, err := os.OpenFile(db.logPath, os.O_CREATE|os.O_RDWR, 0o644)
	if err != nil {
		return err
	}
	if _, err := reopened.Seek(0, io.SeekEnd); err != nil {
		_ = reopened.Close()
		return err
	}
	db.file = reopened
	db.keyDir = newDir
	return nil
}

// Keys returns all live keys in sorted order.
func (db *DB) Keys() []string {
	db.mu.RLock()
	defer db.mu.RUnlock()

	keys := make([]string, 0, len(db.keyDir))
	for k := range db.keyDir {
		keys = append(keys, k)
	}
	slices.Sort(keys)
	return keys
}

// Close syncs and closes the database file.
func (db *DB) Close() error {
	db.mu.Lock()
	defer db.mu.Unlock()

	if db.file == nil {
		return nil
	}
	syncErr := db.file.Sync()
	closeErr := db.file.Close()
	db.file = nil
	if syncErr != nil {
		return syncErr
	}
	return closeErr
}
