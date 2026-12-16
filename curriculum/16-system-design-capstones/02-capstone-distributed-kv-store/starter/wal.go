package distkv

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
	entries []LogEntry
}

// OpenWAL opens (creating if needed) the WAL at path, replays valid
// records, and truncates any torn tail.
func OpenWAL(path string) (*WAL, []LogEntry, error) {
	return nil, nil, ErrNotImplemented
}

func (w *WAL) Append(e LogEntry) error {
	return ErrNotImplemented
}

func (w *WAL) Entries() []LogEntry {
	return nil
}

func (w *WAL) TruncateTo(n int) error {
	return ErrNotImplemented
}

func (w *WAL) Close() error {
	return nil
}
