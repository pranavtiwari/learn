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
	seqHistory  map[string]map[uint64]uint64
	lastApplied uint64
}

func NewKVStore() *KVStore {
	return &KVStore{
		kv:         map[string]string{},
		sessions:   map[string]SessionResult{},
		seqHistory: map[string]map[uint64]uint64{},
	}
}

// Apply advances the store with e if e.Index > lastApplied, applying
// put/delete semantics and recording client sessions. Returns true
// if the entry was applied.
func (s *KVStore) Apply(e LogEntry) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	if e.Index <= s.lastApplied {
		return false
	}
	switch e.Op {
	case OpPut:
		s.kv[e.Key] = e.Value
	case OpDelete:
		delete(s.kv, e.Key)
	default:
		return false
	}
	s.lastApplied = e.Index
	if e.ClientID != "" {
		if s.seqHistory[e.ClientID] == nil {
			s.seqHistory[e.ClientID] = map[uint64]uint64{}
		}
		if _, seen := s.seqHistory[e.ClientID][e.Seq]; !seen {
			s.seqHistory[e.ClientID][e.Seq] = e.Index
		}
		rec, exists := s.sessions[e.ClientID]
		if !exists || e.Seq > rec.Seq {
			s.sessions[e.ClientID] = SessionResult{Seq: e.Seq, Index: e.Index}
		}
	}
	return true
}

func (s *KVStore) Get(key string) (string, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	v, ok := s.kv[key]
	return v, ok
}

func (s *KVStore) LastApplied() uint64 {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.lastApplied
}

// AppliedResult returns the index at which (clientID, seq) applied, if seq
// is covered by the recorded session history or latest applied request.
func (s *KVStore) AppliedResult(clientID string, seq uint64) (uint64, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if hist, ok := s.seqHistory[clientID]; ok {
		if idx, found := hist[seq]; found {
			return idx, true
		}
	}
	rec, ok := s.sessions[clientID]
	if ok && seq <= rec.Seq {
		return rec.Index, true
	}
	return 0, false
}

func (s *KVStore) Snapshot() Snapshot {
	s.mu.Lock()
	defer s.mu.Unlock()
	kv := make(map[string]string, len(s.kv))
	for k, v := range s.kv {
		kv[k] = v
	}
	sessions := make(map[string]SessionResult, len(s.sessions))
	for k, v := range s.sessions {
		sessions[k] = v
	}
	return Snapshot{LastIndex: s.lastApplied, KV: kv, Sessions: sessions}
}

func (s *KVStore) Restore(snap Snapshot) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.kv = make(map[string]string, len(snap.KV))
	for k, v := range snap.KV {
		s.kv[k] = v
	}
	s.sessions = make(map[string]SessionResult, len(snap.Sessions))
	s.seqHistory = make(map[string]map[uint64]uint64, len(snap.Sessions))
	for k, v := range snap.Sessions {
		s.sessions[k] = v
	}
	s.lastApplied = snap.LastIndex
}
