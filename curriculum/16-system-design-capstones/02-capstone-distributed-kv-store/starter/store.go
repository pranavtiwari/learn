package distkv

import "sync"

// SessionResult records the log index at which a client's request applied.
type SessionResult struct {
	Seq   uint64
	Index uint64
}

// Snapshot is a point-in-time copy of the state machine.
type Snapshot struct {
	LastIndex uint64
	KV        map[string]string
	Sessions  map[string]SessionResult
}

// KVStore is an in-memory key-value state machine with client sessions.
type KVStore struct {
	mu          sync.Mutex
	kv          map[string]string
	sessions    map[string]SessionResult
	lastApplied uint64
}

func NewKVStore() *KVStore {
	return &KVStore{kv: map[string]string{}, sessions: map[string]SessionResult{}}
}

// Apply advances the store with e if e.Index > lastApplied. Returns true if applied.
func (s *KVStore) Apply(e LogEntry) bool {
	return false
}

func (s *KVStore) Get(key string) (string, bool) {
	return "", false
}

func (s *KVStore) LastApplied() uint64 {
	return 0
}

// AppliedResult returns the index at which (clientID, seq) applied, if seq
// is covered by the latest applied request of that client.
func (s *KVStore) AppliedResult(clientID string, seq uint64) (uint64, bool) {
	return 0, false
}

func (s *KVStore) Snapshot() Snapshot {
	return Snapshot{}
}

func (s *KVStore) Restore(snap Snapshot) {
}
