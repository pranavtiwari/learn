package scheduler

import (
	"errors"
	"sort"
	"sync"
)

var (
	ErrNotImplemented    = errors.New("TODO: not implemented")
	ErrCycleDetected     = errors.New("cycle detected in job DAG")
	ErrUnknownDependency = errors.New("unknown dependency")
	ErrDuplicateJob      = errors.New("duplicate job id")
	ErrJobNotFound       = errors.New("job not found")
	ErrInvalidState      = errors.New("invalid job state")
	ErrStaleFenceToken   = errors.New("stale fencing token")
	ErrLeaseExpired      = errors.New("lease expired")
	ErrWrongWorker       = errors.New("lease owned by different worker")
	ErrNotInDLQ          = errors.New("job is not in dead-letter queue")
)

type JobState string

const (
	StatePending    JobState = "pending"
	StateReady      JobState = "ready"
	StateRunning    JobState = "running"
	StateSucceeded  JobState = "succeeded"
	StateDeadLetter JobState = "dead_letter"
)

type JobSpec struct {
	ID         string
	DependsOn  []string
	MaxRetries int
	BackoffMs  int64
}

type Lease struct {
	JobID       string
	WorkerID    string
	Token       uint64
	Attempt     int
	ExpiresAtMs int64
}

type JobSnapshot struct {
	ID            string
	State         JobState
	Attempts      int
	LastToken     uint64
	LastError     string
	NextReadyAtMs int64
}

// FencedSink models a downstream storage target that rejects writes carrying stale fencing tokens.
type FencedSink struct {
	mu      sync.Mutex
	values  map[string]string
	highest map[string]uint64
}

func NewFencedSink() *FencedSink {
	return &FencedSink{
		values:  make(map[string]string),
		highest: make(map[string]uint64),
	}
}

func (f *FencedSink) Write(key, value string, token uint64) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	if prev, seen := f.highest[key]; seen && token < prev {
		return ErrStaleFenceToken
	}
	f.values[key] = value
	f.highest[key] = token
	return nil
}

func (f *FencedSink) Read(key string) (string, uint64, bool) {
	f.mu.Lock()
	defer f.mu.Unlock()
	v, ok := f.values[key]
	if !ok {
		return "", 0, false
	}
	return v, f.highest[key], true
}

type jobRecord struct {
	spec          JobSpec
	state         JobState
	attempts      int
	lastToken     uint64
	lastError     string
	nextReadyAtMs int64
	lease         *Lease
}

type Scheduler struct {
	mu         sync.Mutex
	jobs       map[string]*jobRecord
	dependents map[string][]string
	nextToken  uint64
}

func NewScheduler() *Scheduler {
	return &Scheduler{
		jobs:       make(map[string]*jobRecord),
		dependents: make(map[string][]string),
	}
}

func (s *Scheduler) SubmitDAG(jobs []JobSpec) error {
	s.mu.Lock()
	defer s.mu.Unlock()

	batch := make(map[string]JobSpec, len(jobs))
	for _, j := range jobs {
		if j.ID == "" {
			return ErrInvalidState
		}
		if _, dup := batch[j.ID]; dup {
			return ErrDuplicateJob
		}
		if _, exists := s.jobs[j.ID]; exists {
			return ErrDuplicateJob
		}
		if j.MaxRetries < 0 {
			j.MaxRetries = 0
		}
		if j.BackoffMs < 0 {
			j.BackoffMs = 0
		}
		seenDeps := make(map[string]struct{}, len(j.DependsOn))
		deps := make([]string, 0, len(j.DependsOn))
		for _, dep := range j.DependsOn {
			if _, ok := seenDeps[dep]; !ok {
				seenDeps[dep] = struct{}{}
				deps = append(deps, dep)
			}
		}
		j.DependsOn = deps
		batch[j.ID] = j
	}

	for _, j := range batch {
		for _, dep := range j.DependsOn {
			_, inBatch := batch[dep]
			_, inExisting := s.jobs[dep]
			if !inBatch && !inExisting {
				return ErrUnknownDependency
			}
		}
	}

	// 3-color DFS cycle detection across combined dependency graph.
	color := make(map[string]int, len(batch)+len(s.jobs))
	var visit func(id string) bool
	visit = func(id string) bool {
		if color[id] == 1 {
			return true
		}
		if color[id] == 2 {
			return false
		}
		color[id] = 1
		var deps []string
		if spec, ok := batch[id]; ok {
			deps = spec.DependsOn
		} else if rec, ok := s.jobs[id]; ok {
			deps = rec.spec.DependsOn
		}
		for _, dep := range deps {
			if visit(dep) {
				return true
			}
		}
		color[id] = 2
		return false
	}
	for id := range batch {
		if visit(id) {
			return ErrCycleDetected
		}
	}

	for _, j := range jobs {
		spec := batch[j.ID]
		rec := &jobRecord{
			spec:  spec,
			state: StatePending,
		}
		s.jobs[spec.ID] = rec
		for _, dep := range spec.DependsOn {
			s.dependents[dep] = append(s.dependents[dep], spec.ID)
		}
	}
	for _, j := range jobs {
		rec := s.jobs[j.ID]
		if s.allDepsSucceededLocked(rec) {
			rec.state = StateReady
		}
	}
	return nil
}

func (s *Scheduler) allDepsSucceededLocked(rec *jobRecord) bool {
	for _, dep := range rec.spec.DependsOn {
		drec, ok := s.jobs[dep]
		if !ok || drec.state != StateSucceeded {
			return false
		}
	}
	return true
}

func (s *Scheduler) Poll(workerID string, leaseTTLMs, nowMs int64) (Lease, bool) {
	if leaseTTLMs <= 0 {
		return Lease{}, false
	}
	s.mu.Lock()
	defer s.mu.Unlock()

	s.reapExpiredLocked(nowMs)

	var readyIDs []string
	for id, rec := range s.jobs {
		if rec.state == StateReady && rec.nextReadyAtMs <= nowMs {
			readyIDs = append(readyIDs, id)
		}
	}
	if len(readyIDs) == 0 {
		return Lease{}, false
	}
	sort.Strings(readyIDs)

	chosen := s.jobs[readyIDs[0]]
	s.nextToken++
	chosen.attempts++
	chosen.lastToken = s.nextToken
	chosen.state = StateRunning
	lease := Lease{
		JobID:       chosen.spec.ID,
		WorkerID:    workerID,
		Token:       s.nextToken,
		Attempt:     chosen.attempts,
		ExpiresAtMs: nowMs + leaseTTLMs,
	}
	chosen.lease = &lease
	return lease, true
}

func (s *Scheduler) validateActiveLeaseLocked(jobID, workerID string, token uint64, nowMs int64) (*jobRecord, error) {
	rec, ok := s.jobs[jobID]
	if !ok {
		return nil, ErrJobNotFound
	}
	if rec.state != StateRunning || rec.lease == nil {
		if token > 0 && token <= rec.lastToken {
			return nil, ErrStaleFenceToken
		}
		return nil, ErrInvalidState
	}
	if token == 0 || token > rec.lease.Token {
		return nil, ErrInvalidState
	}
	if token < rec.lease.Token {
		return nil, ErrStaleFenceToken
	}
	if workerID != rec.lease.WorkerID {
		return nil, ErrWrongWorker
	}
	if nowMs >= rec.lease.ExpiresAtMs {
		return nil, ErrLeaseExpired
	}
	return rec, nil
}

func (s *Scheduler) Heartbeat(jobID, workerID string, token uint64, leaseTTLMs, nowMs int64) error {
	if leaseTTLMs <= 0 {
		return ErrInvalidState
	}
	s.mu.Lock()
	defer s.mu.Unlock()

	rec, err := s.validateActiveLeaseLocked(jobID, workerID, token, nowMs)
	if err != nil {
		return err
	}
	rec.lease.ExpiresAtMs = nowMs + leaseTTLMs
	return nil
}

func (s *Scheduler) Complete(jobID, workerID string, token uint64, nowMs int64) error {
	s.mu.Lock()
	defer s.mu.Unlock()

	rec, err := s.validateActiveLeaseLocked(jobID, workerID, token, nowMs)
	if err != nil {
		return err
	}
	rec.lease = nil
	rec.state = StateSucceeded
	rec.lastError = ""

	for _, depID := range s.dependents[jobID] {
		drec := s.jobs[depID]
		if drec != nil && drec.state == StatePending && s.allDepsSucceededLocked(drec) {
			drec.state = StateReady
			drec.nextReadyAtMs = nowMs
		}
	}
	return nil
}

func (s *Scheduler) applyFailureLocked(rec *jobRecord, reason string, nowMs int64) {
	rec.lease = nil
	rec.lastError = reason
	if rec.attempts <= rec.spec.MaxRetries {
		shift := rec.attempts - 1
		if shift < 0 {
			shift = 0
		}
		if shift > 30 {
			shift = 30
		}
		backoff := rec.spec.BackoffMs << shift
		rec.state = StateReady
		rec.nextReadyAtMs = nowMs + backoff
		return
	}
	rec.state = StateDeadLetter
}

func (s *Scheduler) Fail(jobID, workerID string, token uint64, reason string, nowMs int64) error {
	s.mu.Lock()
	defer s.mu.Unlock()

	rec, err := s.validateActiveLeaseLocked(jobID, workerID, token, nowMs)
	if err != nil {
		return err
	}
	s.applyFailureLocked(rec, reason, nowMs)
	return nil
}

func (s *Scheduler) ReapExpired(nowMs int64) int {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.reapExpiredLocked(nowMs)
}

func (s *Scheduler) reapExpiredLocked(nowMs int64) int {
	reaped := 0
	for _, rec := range s.jobs {
		if rec.state == StateRunning && rec.lease != nil && nowMs >= rec.lease.ExpiresAtMs {
			expiredAt := rec.lease.ExpiresAtMs
			s.applyFailureLocked(rec, "lease expired", expiredAt)
			reaped++
		}
	}
	return reaped
}

func (s *Scheduler) Status(jobID string) (JobSnapshot, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	rec, ok := s.jobs[jobID]
	if !ok {
		return JobSnapshot{}, ErrJobNotFound
	}
	return JobSnapshot{
		ID:            rec.spec.ID,
		State:         rec.state,
		Attempts:      rec.attempts,
		LastToken:     rec.lastToken,
		LastError:     rec.lastError,
		NextReadyAtMs: rec.nextReadyAtMs,
	}, nil
}

func (s *Scheduler) DLQ() []string {
	s.mu.Lock()
	defer s.mu.Unlock()
	var out []string
	for id, rec := range s.jobs {
		if rec.state == StateDeadLetter {
			out = append(out, id)
		}
	}
	sort.Strings(out)
	return out
}

func (s *Scheduler) ReplayDLQ(jobID string, nowMs int64) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	rec, ok := s.jobs[jobID]
	if !ok {
		return ErrJobNotFound
	}
	if rec.state != StateDeadLetter {
		return ErrNotInDLQ
	}
	rec.attempts = 0
	rec.lastError = ""
	rec.nextReadyAtMs = nowMs
	if s.allDepsSucceededLocked(rec) {
		rec.state = StateReady
	} else {
		rec.state = StatePending
	}
	return nil
}
