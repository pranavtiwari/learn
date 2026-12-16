package logicalclocks

import "sync"

// LamportClock implements a thread-safe scalar Lamport logical clock.
type LamportClock struct {
	mu      sync.Mutex
	counter uint64
}

// NewLamportClock creates a new LamportClock initialized to 0.
func NewLamportClock() *LamportClock {
	return &LamportClock{}
}

// Tick advances the clock by 1 for a local or send event and returns the new timestamp.
func (lc *LamportClock) Tick() uint64 {
	lc.mu.Lock()
	defer lc.mu.Unlock()
	lc.counter++
	return lc.counter
}

// Update advances the clock on message receipt: max(counter, received) + 1.
func (lc *LamportClock) Update(received uint64) uint64 {
	lc.mu.Lock()
	defer lc.mu.Unlock()
	if received > lc.counter {
		lc.counter = received
	}
	lc.counter++
	return lc.counter
}

// Time returns the current logical timestamp without modifying it.
func (lc *LamportClock) Time() uint64 {
	lc.mu.Lock()
	defer lc.mu.Unlock()
	return lc.counter
}

// CausalOrder describes the partial-order relationship between two vector clocks.
type CausalOrder int

const (
	Equal CausalOrder = iota
	Before
	After
	Concurrent
)

func (o CausalOrder) String() string {
	switch o {
	case Equal:
		return "Equal"
	case Before:
		return "Before"
	case After:
		return "After"
	case Concurrent:
		return "Concurrent"
	default:
		return "Unknown"
	}
}

// VectorClock tracks causal history across named nodes.
type VectorClock struct {
	entries map[string]uint64
}

// NewVectorClock creates an empty VectorClock.
func NewVectorClock() *VectorClock {
	return &VectorClock{entries: make(map[string]uint64)}
}

// Increment increments nodeID's counter by 1 and returns the updated value.
func (vc *VectorClock) Increment(nodeID string) uint64 {
	if vc.entries == nil {
		vc.entries = make(map[string]uint64)
	}
	vc.entries[nodeID]++
	return vc.entries[nodeID]
}

// Get returns the counter for nodeID (0 if absent).
func (vc *VectorClock) Get(nodeID string) uint64 {
	if vc == nil || vc.entries == nil {
		return 0
	}
	return vc.entries[nodeID]
}

// Copy returns a deep copy of the VectorClock.
func (vc *VectorClock) Copy() *VectorClock {
	cp := NewVectorClock()
	if vc == nil {
		return cp
	}
	for k, v := range vc.entries {
		cp.entries[k] = v
	}
	return cp
}

// Merge updates vc in place to the component-wise maximum of vc and other.
// If other is nil, Merge is a no-op.
func (vc *VectorClock) Merge(other *VectorClock) {
	if other == nil {
		return
	}
	if vc.entries == nil {
		vc.entries = make(map[string]uint64)
	}
	for k, v := range other.entries {
		if v > vc.entries[k] {
			vc.entries[k] = v
		}
	}
}

// Compare determines whether vc is Equal, Before, After, or Concurrent with other.
// Missing entries are treated as 0.
func (vc *VectorClock) Compare(other *VectorClock) CausalOrder {
	hasLess := false
	hasGreater := false

	var left, right map[string]uint64
	if vc != nil {
		left = vc.entries
	}
	if other != nil {
		right = other.entries
	}

	for k, lv := range left {
		rv := right[k]
		if lv < rv {
			hasLess = true
		} else if lv > rv {
			hasGreater = true
		}
		if hasLess && hasGreater {
			return Concurrent
		}
	}

	for k, rv := range right {
		if _, seen := left[k]; seen {
			continue
		}
		// lv is 0 because k is absent from left.
		if 0 < rv {
			hasLess = true
			if hasGreater {
				return Concurrent
			}
		}
	}

	switch {
	case !hasLess && !hasGreater:
		return Equal
	case hasLess && !hasGreater:
		return Before
	default:
		return After
	}
}

// HappensBefore reports whether vc causally precedes other (vc -> other).
func (vc *VectorClock) HappensBefore(other *VectorClock) bool {
	return vc.Compare(other) == Before
}

// IsConcurrent reports whether vc and other are causally incomparable (vc || other).
func (vc *VectorClock) IsConcurrent(other *VectorClock) bool {
	return vc.Compare(other) == Concurrent
}

// VersionedValue stores a value paired with its causal vector clock.
type VersionedValue struct {
	Value string
	Clock *VectorClock
}

// CausalStore is an in-memory Dynamo-style key-value store that retains
// concurrent sibling versions instead of silently dropping writes.
type CausalStore struct {
	mu   sync.RWMutex
	data map[string][]VersionedValue
}

// NewCausalStore creates an empty CausalStore.
func NewCausalStore() *CausalStore {
	return &CausalStore{data: make(map[string][]VersionedValue)}
}

// Put writes value for key at nodeID using the caller's causal context (may be nil).
// It advances the clock for nodeID, prunes existing siblings causally dominated
// by (Before or Equal to) the new clock, preserves the antichain (ignoring the
// write if an existing version is After the new clock), and returns a copy of
// the newly created vector clock.
func (s *CausalStore) Put(key, value, nodeID string, context *VectorClock) *VectorClock {
	newClock := NewVectorClock()
	if context != nil {
		newClock = context.Copy()
	}
	newClock.Increment(nodeID)

	s.mu.Lock()
	defer s.mu.Unlock()

	existing := s.data[key]
	kept := make([]VersionedValue, 0, len(existing)+1)
	dominated := false
	for _, v := range existing {
		ord := v.Clock.Compare(newClock)
		if ord == After {
			dominated = true
		}
		if ord == Before || ord == Equal {
			continue
		}
		kept = append(kept, v)
	}
	if !dominated {
		kept = append(kept, VersionedValue{
			Value: value,
			Clock: newClock.Copy(),
		})
	}
	s.data[key] = kept
	return newClock.Copy()
}

// Get returns defensive copies of all current sibling versions for key.
func (s *CausalStore) Get(key string) []VersionedValue {
	s.mu.RLock()
	defer s.mu.RUnlock()

	versions := s.data[key]
	if len(versions) == 0 {
		return nil
	}
	out := make([]VersionedValue, len(versions))
	for i, v := range versions {
		out[i] = VersionedValue{
			Value: v.Value,
			Clock: v.Clock.Copy(),
		}
	}
	return out
}

// MergeReplica merges remote sibling versions into key's local versions,
// pruning any version strictly dominated (Before) by another and deduplicating
// versions with Equal clocks.
func (s *CausalStore) MergeReplica(key string, remote []VersionedValue) {
	s.mu.Lock()
	defer s.mu.Unlock()

	combined := make([]VersionedValue, 0, len(s.data[key])+len(remote))
	for _, v := range s.data[key] {
		combined = append(combined, VersionedValue{Value: v.Value, Clock: v.Clock.Copy()})
	}
	for _, v := range remote {
		combined = append(combined, VersionedValue{Value: v.Value, Clock: v.Clock.Copy()})
	}

	s.data[key] = compactSiblings(combined)
}

func compactSiblings(versions []VersionedValue) []VersionedValue {
	kept := make([]VersionedValue, 0, len(versions))
	for i, cand := range versions {
		dominated := false
		for j, other := range versions {
			if i == j {
				continue
			}
			if cand.Clock.Compare(other.Clock) == Before {
				dominated = true
				break
			}
		}
		if dominated {
			continue
		}
		duplicate := false
		for _, prev := range kept {
			if cand.Clock.Compare(prev.Clock) == Equal {
				duplicate = true
				break
			}
		}
		if !duplicate {
			kept = append(kept, cand)
		}
	}
	return kept
}
