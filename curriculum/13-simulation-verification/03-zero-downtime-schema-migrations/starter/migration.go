package migrations

import (
	"errors"
	"strings"
	"sync"
)

var (
	ErrNotImplemented     = errors.New("TODO: not implemented")
	ErrInvalidTransition  = errors.New("invalid phase transition")
	ErrBackfillIncomplete = errors.New("backfill incomplete")
	ErrParityMismatch     = errors.New("parity mismatch")
	ErrSchemaContracted   = errors.New("legacy schema contracted")
)

type Phase int

const (
	PhaseIdle Phase = iota
	PhaseExpand
	PhaseDualWrite
	PhaseBackfill
	PhaseShadowRead
	PhaseCutover
	PhaseContract
)

func (p Phase) String() string {
	switch p {
	case PhaseIdle:
		return "Idle"
	case PhaseExpand:
		return "Expand"
	case PhaseDualWrite:
		return "DualWrite"
	case PhaseBackfill:
		return "Backfill"
	case PhaseShadowRead:
		return "ShadowRead"
	case PhaseCutover:
		return "Cutover"
	case PhaseContract:
		return "Contract"
	default:
		return "Unknown"
	}
}

type LegacyUser struct {
	Key      string
	FullName string
	Version  uint64
	Deleted  bool
}

type NewUser struct {
	Key       string
	FirstName string
	LastName  string
	Version   uint64
	Deleted   bool
}

// SplitFullName transforms a LegacyUser into a NewUser by splitting on the first space.
func SplitFullName(u LegacyUser) NewUser {
	first, last, _ := strings.Cut(u.FullName, " ")
	return NewUser{
		Key:       u.Key,
		FirstName: first,
		LastName:  last,
		Version:   u.Version,
		Deleted:   u.Deleted,
	}
}

// JoinFullName reverse-transforms a NewUser into a LegacyUser.
func JoinFullName(u NewUser) LegacyUser {
	full := u.FirstName
	if u.LastName != "" {
		full = u.FirstName + " " + u.LastName
	}
	return LegacyUser{
		Key:      u.Key,
		FullName: full,
		Version:  u.Version,
		Deleted:  u.Deleted,
	}
}

type Diff struct {
	Key      string
	Legacy   *LegacyUser
	Expected NewUser
	Actual   *NewUser
	Reason   string
}

type ShadowStats struct {
	Reads      int
	Matches    int
	Mismatches int
	LastDiffs  []Diff
}

type BackfillProgress struct {
	Cursor       string
	Processed    int
	SkippedNewer int
	Tombstoned   int
	Done         bool
}

type Orchestrator struct {
	mu        sync.Mutex
	phase     Phase
	nextVer   uint64
	legacy    map[string]LegacyUser
	newStore  map[string]NewUser
	transform func(LegacyUser) NewUser
	reverse   func(NewUser) LegacyUser
	progress  BackfillProgress
	shadow    ShadowStats
}

func NewOrchestrator(transform func(LegacyUser) NewUser, reverse func(NewUser) LegacyUser) *Orchestrator {
	if transform == nil {
		transform = SplitFullName
	}
	if reverse == nil {
		reverse = JoinFullName
	}
	return &Orchestrator{
		phase:     PhaseIdle,
		legacy:    make(map[string]LegacyUser),
		newStore:  make(map[string]NewUser),
		transform: transform,
		reverse:   reverse,
	}
}

func (o *Orchestrator) Phase() Phase {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.phase
}

func (o *Orchestrator) Advance(target Phase) error {
	// TODO: Validate single-step phase progression, enforce backfill/parity gates,
	// and drop legacy state upon entering PhaseContract.
	return ErrNotImplemented
}

func (o *Orchestrator) Rollback(target Phase) error {
	// TODO: Allow rolling back to an earlier phase (>= PhaseDualWrite) while not contracted.
	return ErrNotImplemented
}

func (o *Orchestrator) WriteV1(key, fullName string) (uint64, error) {
	// TODO: Write to legacy store (and dual-write to newStore once PhaseDualWrite+ is active).
	return 0, ErrNotImplemented
}

func (o *Orchestrator) DeleteV1(key string) (uint64, error) {
	// TODO: Write delete tombstone to legacy store (and dual-write tombstone in PhaseDualWrite+).
	return 0, ErrNotImplemented
}

func (o *Orchestrator) WriteV2(key, firstName, lastName string) (uint64, error) {
	// TODO: Write to newStore (valid in PhaseDualWrite+); reverse dual-write to legacy before Contract.
	return 0, ErrNotImplemented
}

func (o *Orchestrator) DeleteV2(key string) (uint64, error) {
	// TODO: Tombstone key in newStore and reverse dual-write before Contract.
	return 0, ErrNotImplemented
}

func (o *Orchestrator) Read(key string) (NewUser, bool, error) {
	// TODO: Read from legacy before Cutover (recording shadow comparison during ShadowRead),
	// and from newStore once Cutover or Contract is active.
	return NewUser{}, false, ErrNotImplemented
}

func (o *Orchestrator) ShadowRead(key string) (NewUser, bool, *Diff, error) {
	// TODO: Compare transform(legacy[key]) against newStore[key] and record ShadowStats.
	return NewUser{}, false, nil, ErrNotImplemented
}

func (o *Orchestrator) ShadowStats() ShadowStats {
	o.mu.Lock()
	defer o.mu.Unlock()
	out := o.shadow
	out.LastDiffs = append([]Diff(nil), o.shadow.LastDiffs...)
	return out
}

func (o *Orchestrator) BackfillBatch(batchSize int) (BackfillProgress, error) {
	// TODO: Resume keyset scan from o.progress.Cursor, copying up to batchSize records
	// into newStore only when !exists || newRec.Version < legRec.Version.
	return BackfillProgress{}, ErrNotImplemented
}

func (o *Orchestrator) ResetBackfillCursor() {
	o.mu.Lock()
	defer o.mu.Unlock()
	o.progress.Cursor = ""
	o.progress.Done = false
}

func (o *Orchestrator) VerifyParity() ([]Diff, error) {
	// TODO: Compare every key in legacy union newStore and return all mismatches.
	return nil, ErrNotImplemented
}

// InjectDriftForTest simulates silent drift in newStore so tests can verify shadow-read and parity detection.
func (o *Orchestrator) InjectDriftForTest(key string, bad NewUser) {
	o.mu.Lock()
	defer o.mu.Unlock()
	bad.Key = key
	o.newStore[key] = bad
}
