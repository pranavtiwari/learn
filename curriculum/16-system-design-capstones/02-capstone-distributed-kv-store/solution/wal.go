package distkv

import (
	"encoding/binary"
	"hash/crc32"
	"io"
	"os"
	"path/filepath"
)

// Op is a log entry operation kind.
type Op string

const (
	OpPut    Op = "put"
	OpDelete Op = "delete"
)

// LogEntry is one replicated state-machine command.
type LogEntry struct {
	Index    uint64
	Term     uint64
	Op       Op
	Key      string
	Value    string
	ClientID string
	Seq      uint64
}

// WAL is an append-only CRC-framed write-ahead log file.
// Record format: u32BE payloadLen | payload | u32BE crc32(payload).
type WAL struct {
	path    string
	file    *os.File
	entries []LogEntry
}

func encodeEntry(e LogEntry) []byte {
	var buf []byte
	buf = binary.AppendUvarint(buf, e.Index)
	buf = binary.AppendUvarint(buf, e.Term)
	if e.Op == OpDelete {
		buf = append(buf, 'd')
	} else {
		buf = append(buf, 'p')
	}
	buf = binary.AppendUvarint(buf, e.Seq)
	for _, s := range []string{e.Key, e.Value, e.ClientID} {
		buf = binary.AppendUvarint(buf, uint64(len(s)))
		buf = append(buf, s...)
	}
	return buf
}

func decodeEntry(payload []byte) (LogEntry, error) {
	var e LogEntry
	next := func() (uint64, error) {
		v, n := binary.Uvarint(payload)
		if n <= 0 {
			return 0, errCorrupt
		}
		payload = payload[n:]
		return v, nil
	}
	var err error
	if e.Index, err = next(); err != nil {
		return e, err
	}
	if e.Term, err = next(); err != nil {
		return e, err
	}
	if len(payload) < 1 {
		return e, errCorrupt
	}
	if payload[0] == 'd' {
		e.Op = OpDelete
	} else {
		e.Op = OpPut
	}
	payload = payload[1:]
	if e.Seq, err = next(); err != nil {
		return e, err
	}
	fields := make([]*string, 3)
	fields[0], fields[1], fields[2] = &e.Key, &e.Value, &e.ClientID
	for _, f := range fields {
		var ln uint64
		if ln, err = next(); err != nil {
			return e, err
		}
		if uint64(len(payload)) < ln {
			return e, errCorrupt
		}
		*f = string(payload[:ln])
		payload = payload[ln:]
	}
	return e, nil
}

var errCorrupt = io.ErrUnexpectedEOF

// OpenWAL opens (creating parent dirs and file if needed) the WAL at
// path, replays valid records, and truncates any torn tail at the
// first incomplete or checksum-failing record.
func OpenWAL(path string) (*WAL, []LogEntry, error) {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return nil, nil, err
	}
	f, err := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0o644)
	if err != nil {
		return nil, nil, err
	}
	if _, err := f.Seek(0, io.SeekStart); err != nil {
		f.Close()
		return nil, nil, err
	}
	data, err := io.ReadAll(f)
	if err != nil {
		f.Close()
		return nil, nil, err
	}
	var entries []LogEntry
	good := 0
	for good < len(data) {
		if len(data)-good < 4 {
			break
		}
		plen := int(binary.BigEndian.Uint32(data[good:]))
		if plen < 0 || good+4+plen+4 > len(data) {
			break
		}
		payload := data[good+4 : good+4+plen]
		crc := binary.BigEndian.Uint32(data[good+4+plen:])
		if crc32.ChecksumIEEE(payload) != crc {
			break
		}
		entry, derr := decodeEntry(payload)
		if derr != nil {
			break
		}
		entries = append(entries, entry)
		good += 4 + plen + 4
	}
	if good < len(data) {
		if err := f.Truncate(int64(good)); err != nil {
			f.Close()
			return nil, nil, err
		}
	}
	if _, err := f.Seek(0, io.SeekEnd); err != nil {
		f.Close()
		return nil, nil, err
	}
	return &WAL{path: path, file: f, entries: entries}, append([]LogEntry(nil), entries...), nil
}

func frameEntry(e LogEntry) []byte {
	payload := encodeEntry(e)
	frame := make([]byte, 4+len(payload)+4)
	binary.BigEndian.PutUint32(frame[0:4], uint32(len(payload)))
	copy(frame[4:4+len(payload)], payload)
	binary.BigEndian.PutUint32(frame[4+len(payload):], crc32.ChecksumIEEE(payload))
	return frame
}

// Append frames, writes, and syncs one record.
func (w *WAL) Append(e LogEntry) error {
	if w.file == nil {
		return ErrInvalidInput
	}
	frame := frameEntry(e)
	if _, err := w.file.Write(frame); err != nil {
		return err
	}
	if err := w.file.Sync(); err != nil {
		return err
	}
	w.entries = append(w.entries, e)
	return nil
}

// Entries returns a copy of all valid records in order.
func (w *WAL) Entries() []LogEntry {
	return append([]LogEntry(nil), w.entries...)
}

// TruncateTo keeps only the first n records, rewriting the file.
func (w *WAL) TruncateTo(n int) error {
	if n < 0 || n > len(w.entries) {
		return ErrInvalidInput
	}
	kept := append([]LogEntry(nil), w.entries[:n]...)
	return w.rewrite(kept)
}

func (w *WAL) rewrite(entries []LogEntry) error {
	path := w.path
	tmpPath := path + ".tmp"
	f, err := os.OpenFile(tmpPath, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o644)
	if err != nil {
		return err
	}
	for _, e := range entries {
		if _, err := f.Write(frameEntry(e)); err != nil {
			_ = f.Close()
			_ = os.Remove(tmpPath)
			return err
		}
	}
	if err := f.Sync(); err != nil {
		_ = f.Close()
		_ = os.Remove(tmpPath)
		return err
	}
	if err := f.Close(); err != nil {
		_ = os.Remove(tmpPath)
		return err
	}
	_ = w.Close()
	if err := os.Rename(tmpPath, path); err != nil {
		return err
	}
	nw, _, err := OpenWAL(path)
	if err != nil {
		return err
	}
	*w = *nw
	return nil
}

// Close flushes and closes the underlying file. Safe to call twice.
func (w *WAL) Close() error {
	if w.file == nil {
		return nil
	}
	err := w.file.Close()
	w.file = nil
	return err
}
