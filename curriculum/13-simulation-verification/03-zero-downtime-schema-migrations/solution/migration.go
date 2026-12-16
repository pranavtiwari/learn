package migrations

import (
	"errors"
	"sort"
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
	cursorSet bool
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
	o.mu.Lock()
	defer o.mu.Unlock()

	if target != o.phase+1 {
		return ErrInvalidTransition
	}
	switch target {
	case PhaseExpand:
		if o.newStore == nil {
			o.newStore = make(map[string]NewUser)
		}
	case PhaseBackfill:
		o.progress.Cursor = ""
		o.cursorSet = false
		o.progress.Done = false
	case PhaseShadowRead:
		if !o.progress.Done {
			return ErrBackfillIncomplete
		}
	case PhaseCutover:
		diffs := o.verifyParityLocked()
		if len(diffs) > 0 {
			return ErrParityMismatch
		}
	case PhaseContract:
		// Drop legacy schema; irreversible.
		o.legacy = nil
	}
	o.phase = target
	return nil
}

func (o *Orchestrator) Rollback(target Phase) error {
	o.mu.Lock()
	defer o.mu.Unlock()

	if o.phase == PhaseContract {
		return ErrSchemaContracted
	}
	if target >= o.phase || target < PhaseDualWrite {
		return ErrInvalidTransition
	}
	if target == PhaseBackfill {
		o.progress.Done = false
	}
	o.phase = target
	return nil
}

func (o *Orchestrator) WriteV1(key, fullName string) (uint64, error) {
	o.mu.Lock()
	defer o.mu.Unlock()

	if o.phase == PhaseContract {
		return 0, ErrSchemaContracted
	}
	o.nextVer++
	ver := o.nextVer
	leg := LegacyUser{
		Key:      key,
		FullName: fullName,
		Version:  ver,
	}
	o.legacy[key] = leg
	if o.phase >= PhaseDualWrite {
		o.newStore[key] = o.transform(leg)
	}
	return ver, nil
}

func (o *Orchestrator) DeleteV1(key string) (uint64, error) {
	o.mu.Lock()
	defer o.mu.Unlock()

	if o.phase == PhaseContract {
		return 0, ErrSchemaContracted
	}
	o.nextVer++
	ver := o.nextVer
	leg := LegacyUser{
		Key:     key,
		Version: ver,
		Deleted: true,
	}
	o.legacy[key] = leg
	if o.phase >= PhaseDualWrite {
		o.newStore[key] = o.transform(leg)
	}
	return ver, nil
}

func (o *Orchestrator) WriteV2(key, firstName, lastName string) (uint64, error) {
	o.mu.Lock()
	defer o.mu.Unlock()

	if o.phase < PhaseDualWrite {
		return 0, ErrInvalidTransition
	}
	o.nextVer++
	ver := o.nextVer
	rec := NewUser{
		Key:       key,
		FirstName: firstName,
		LastName:  lastName,
		Version:   ver,
	}
	o.newStore[key] = rec
	if o.phase < PhaseContract {
		o.legacy[key] = o.reverse(rec)
	}
	return ver, nil
}

func (o *Orchestrator) DeleteV2(key string) (uint64, error) {
	o.mu.Lock()
	defer o.mu.Unlock()

	if o.phase < PhaseDualWrite {
		return 0, ErrInvalidTransition
	}
	o.nextVer++
	ver := o.nextVer
	rec := NewUser{
		Key:     key,
		Version: ver,
		Deleted: true,
	}
	o.newStore[key] = rec
	if o.phase < PhaseContract {
		o.legacy[key] = o.reverse(rec)
	}
	return ver, nil
}

func (o *Orchestrator) Read(key string) (NewUser, bool, error) {
	o.mu.Lock()
	defer o.mu.Unlock()

	if o.phase < PhaseCutover {
		if o.phase == PhaseShadowRead {
			u, ok, _ := o.shadowReadLocked(key)
			return u, ok, nil
		}
		leg, ok := o.legacy[key]
		if !ok || leg.Deleted {
			return NewUser{}, false, nil
		}
		return o.transform(leg), true, nil
	}
	rec, ok := o.newStore[key]
	if !ok || rec.Deleted {
		return NewUser{}, false, nil
	}
	return rec, true, nil
}

func (o *Orchestrator) ShadowRead(key string) (NewUser, bool, *Diff, error) {
	o.mu.Lock()
	defer o.mu.Unlock()

	if o.phase == PhaseContract {
		return NewUser{}, false, nil, ErrSchemaContracted
	}
	if o.phase < PhaseExpand {
		return NewUser{}, false, nil, ErrInvalidTransition
	}
	u, ok, diff := o.shadowReadLocked(key)
	return u, ok, diff, nil
}

func (o *Orchestrator) shadowReadLocked(key string) (NewUser, bool, *Diff) {
	o.shadow.Reads++
	diff := o.compareKeyLocked(key)
	if diff == nil {
		o.shadow.Matches++
	} else {
		o.shadow.Mismatches++
		o.shadow.LastDiffs = append(o.shadow.LastDiffs, *diff)
		if len(o.shadow.LastDiffs) > 20 {
			o.shadow.LastDiffs = o.shadow.LastDiffs[len(o.shadow.LastDiffs)-20:]
		}
	}
	leg, ok := o.legacy[key]
	if !ok || leg.Deleted {
		return NewUser{}, false, diff
	}
	return o.transform(leg), true, diff
}

func (o *Orchestrator) ShadowStats() ShadowStats {
	o.mu.Lock()
	defer o.mu.Unlock()
	out := o.shadow
	out.LastDiffs = append([]Diff(nil), o.shadow.LastDiffs...)
	return out
}

func (o *Orchestrator) BackfillBatch(batchSize int) (BackfillProgress, error) {
	o.mu.Lock()
	defer o.mu.Unlock()

	if o.phase == PhaseContract {
		return o.progress, ErrSchemaContracted
	}
	if o.phase != PhaseBackfill && o.phase != PhaseShadowRead {
		return o.progress, ErrInvalidTransition
	}
	if batchSize <= 0 {
		return o.progress, ErrInvalidTransition
	}
	if o.progress.Done {
		return o.progress, nil
	}

	keys := make([]string, 0, len(o.legacy))
	for k := range o.legacy {
		if !o.cursorSet || k > o.progress.Cursor {
			keys = append(keys, k)
		}
	}
	sort.Strings(keys)

	if len(keys) == 0 {
		o.progress.Done = true
		return o.progress, nil
	}

	limit := batchSize
	if limit > len(keys) {
		limit = len(keys)
	}
	for i := 0; i < limit; i++ {
		k := keys[i]
		leg := o.legacy[k]
		cur, exists := o.newStore[k]
		if !exists || cur.Version < leg.Version {
			o.newStore[k] = o.transform(leg)
			if leg.Deleted {
				o.progress.Tombstoned++
			}
		} else {
			o.progress.SkippedNewer++
		}
		o.progress.Processed++
		o.progress.Cursor = k
		o.cursorSet = true
	}
	if limit == len(keys) {
		o.progress.Done = true
	}
	return o.progress, nil
}

func (o *Orchestrator) ResetBackfillCursor() {
	o.mu.Lock()
	defer o.mu.Unlock()
	o.progress.Cursor = ""
	o.cursorSet = false
	o.progress.Done = false
}

func (o *Orchestrator) VerifyParity() ([]Diff, error) {
	o.mu.Lock()
	defer o.mu.Unlock()

	if o.phase == PhaseContract {
		return nil, ErrSchemaContracted
	}
	if o.phase < PhaseExpand {
		return nil, ErrInvalidTransition
	}
	return o.verifyParityLocked(), nil
}

func (o *Orchestrator) verifyParityLocked() []Diff {
	seen := make(map[string]struct{}, len(o.legacy)+len(o.newStore))
	for k := range o.legacy {
		seen[k] = struct{}{}
	}
	for k := range o.newStore {
		seen[k] = struct{}{}
	}
	keys := make([]string, 0, len(seen))
	for k := range seen {
		keys = append(keys, k)
	}
	sort.Strings(keys)

	var diffs []Diff
	for _, k := range keys {
		if d := o.compareKeyLocked(k); d != nil {
			diffs = append(diffs, *d)
		}
	}
	return diffs
}

func (o *Orchestrator) compareKeyLocked(key string) *Diff {
	leg, hasLeg := o.legacy[key]
	actual, hasNew := o.newStore[key]

	legLive := hasLeg && !leg.Deleted
	newLive := hasNew && !actual.Deleted

	if !legLive && !newLive {
		return nil
	}
	if legLive && !newLive {
		lcopy := leg
		exp := o.transform(leg)
		var acopy *NewUser
		if hasNew {
			tmp := actual
			acopy = &tmp
		}
		return &Diff{
			Key:      key,
			Legacy:   &lcopy,
			Expected: exp,
			Actual:   acopy,
			Reason:   "missing or tombstoned in new store",
		}
	}
	if !legLive && newLive {
		var lcopy *LegacyUser
		if hasLeg {
			tmp := leg
			lcopy = &tmp
		}
		acopy := actual
		return &Diff{
			Key:    key,
			Legacy: lcopy,
			Actual: &acopy,
			Reason: "unexpected live record in new store",
		}
	}

	exp := o.transform(leg)
	if exp.FirstName != actual.FirstName || exp.LastName != actual.LastName {
		lcopy := leg
		acopy := actual
		return &Diff{
			Key:      key,
			Legacy:   &lcopy,
			Expected: exp,
			Actual:   &acopy,
			Reason:   "field mismatch",
		}
	}
	return nil
}

// InjectDriftForTest simulates silent drift in newStore so tests can verify shadow-read and parity detection.
func (o *Orchestrator) InjectDriftForTest(key string, bad NewUser) {
	o.mu.Lock()
	defer o.mu.Unlock()
	bad.Key = key
	o.newStore[key] = bad
}
