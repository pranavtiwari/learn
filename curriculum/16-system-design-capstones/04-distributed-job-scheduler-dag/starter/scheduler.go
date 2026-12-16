package scheduler

import (
	"errors"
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
	// TODO: Reject writes where token is strictly less than the highest token previously seen for key.
	return ErrNotImplemented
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

type Scheduler struct {
	mu sync.Mutex
}

func NewScheduler() *Scheduler {
	return &Scheduler{}
}

func (s *Scheduler) SubmitDAG(jobs []JobSpec) error {
	// TODO: Atomically validate job IDs, dependencies, and acyclicity, then insert ready/pending jobs.
	return ErrNotImplemented
}

func (s *Scheduler) Poll(workerID string, leaseTTLMs, nowMs int64) (Lease, bool) {
	// TODO: Reap expired leases, pick smallest ready JobID with NextReadyAtMs <= nowMs,
	// increment global fencing token and job attempts, and issue a time-bounded Lease.
	return Lease{}, false
}

func (s *Scheduler) Heartbeat(jobID, workerID string, token uint64, leaseTTLMs, nowMs int64) error {
	// TODO: Validate active lease ownership, fencing token, and expiry, then extend ExpiresAtMs.
	return ErrNotImplemented
}

func (s *Scheduler) Complete(jobID, workerID string, token uint64, nowMs int64) error {
	// TODO: Validate active lease, mark StateSucceeded, and promote unblocked downstream jobs to StateReady.
	return ErrNotImplemented
}

func (s *Scheduler) Fail(jobID, workerID string, token uint64, reason string, nowMs int64) error {
	// TODO: Validate active lease, apply exponential backoff if retries remain, else move to StateDeadLetter.
	return ErrNotImplemented
}

func (s *Scheduler) ReapExpired(nowMs int64) int {
	// TODO: Reclaim expired leases and apply retry/DLQ policy; return count of reaped jobs.
	return 0
}

func (s *Scheduler) Status(jobID string) (JobSnapshot, error) {
	// TODO: Return current JobSnapshot or ErrJobNotFound.
	return JobSnapshot{}, ErrNotImplemented
}

func (s *Scheduler) DLQ() []string {
	// TODO: Return sorted JobIDs currently in StateDeadLetter.
	return nil
}

func (s *Scheduler) ReplayDLQ(jobID string, nowMs int64) error {
	// TODO: Reset retry counter and re-queue a dead-lettered job back to Ready (or Pending).
	return ErrNotImplemented
}
