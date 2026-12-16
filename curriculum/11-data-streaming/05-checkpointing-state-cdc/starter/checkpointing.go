// Package checkpointing: starter stubs for lesson 11-05.
// Implement every TODO so the tests in ../tests pass.
package checkpointing

import "errors"

// ErrCrashed is returned by SendRecord/InjectBarrier/ReplayFromSource between Crash and Restore.
var ErrCrashed = errors.New("checkpointing: pipeline has crashed; call Restore")

// ErrCorruptData is returned (wrapped) when a snapshot/checkpoint fails validation.
var ErrCorruptData = errors.New("checkpointing: corrupt data")

// Output is one sink emission: running per-key aggregate after a record.
type Output struct {
	Key   string
	Total int64
	Count int64
}

// Snapshot is durable state captured atomically at a completed barrier.
type Snapshot struct {
	BarrierID uint64
	Totals    map[string]int64
	Counts    map[string]int64
	Offsets   []int64
	Outputs   []Output
}

// StateBackend persists snapshots atomically (all-or-nothing).
type StateBackend interface {
	SaveSnapshot(s *Snapshot) error
	LoadSnapshot() (*Snapshot, bool, error) // (nil, false, nil) when none exists
}

// FileBackend stores one snapshot as <dir>/snapshot.bin (temp+fsync+rename, CRC32).
type FileBackend struct{ dir string }

// NewFileBackend creates a backend rooted at dir.
func NewFileBackend(dir string) *FileBackend { return &FileBackend{dir: dir} }

// SaveSnapshot atomically replaces the stored snapshot; rejects snapshots
// whose Totals/Counts key sets are asymmetric.
func (b *FileBackend) SaveSnapshot(s *Snapshot) error {
	return errors.New("TODO: implement FileBackend.SaveSnapshot (CRC frame + temp/fsync/rename)")
}

// LoadSnapshot loads the stored snapshot, rejecting corrupt files.
func (b *FileBackend) LoadSnapshot() (*Snapshot, bool, error) {
	return nil, false, errors.New("TODO: implement FileBackend.LoadSnapshot")
}

// Pipeline is the Source -> Operator -> Sink simulation. Fill in its fields
// and methods below; NewPipeline already wires the zero state.
type Pipeline struct {
	backend   StateBackend
	numInputs int
	totals    map[string]int64
	counts    map[string]int64
	outputs   []Output
	crashed   bool
}

// NewPipeline creates a pipeline; numInputs < 1 is treated as 1, nil backend
// uses a volatile in-memory backend.
func NewPipeline(backend StateBackend, numInputs int) *Pipeline {
	if numInputs < 1 {
		numInputs = 1
	}
	return &Pipeline{
		backend:   backend,
		numInputs: numInputs,
		totals:    map[string]int64{},
		counts:    map[string]int64{},
	}
}

// SendRecord appends a record to one input's source log (next per-input
// offset) and delivers it synchronously, buffering it if a barrier is
// pending on that input. ErrCrashed while crashed; error on bad input/empty key.
func (p *Pipeline) SendRecord(input int, key string, delta int64) error {
	return errors.New("TODO: implement SendRecord")
}

// InjectBarrier delivers a barrier on one input; on completion of the same
// id across all inputs, snapshot state to the backend and release buffered
// post-barrier records in arrival order. Validate admissibility BEFORE
// appending to the durable log (rejected barriers must not poison replay);
// if the snapshot save fails at completion, re-delivering the completing
// barrier retries the save.
func (p *Pipeline) InjectBarrier(input int, id uint64) error {
	return errors.New("TODO: implement InjectBarrier")
}

// Crash discards volatile operator/sink state, rolling Outputs back to the
// in-memory last snapshot (single pipeline owner per backend assumed),
// keeping the durable source log and persisted snapshot.
func (p *Pipeline) Crash() { p.crashed = true }

// Restore reloads the last snapshot (or empty state) and re-arms the pipeline:
// send-side source counters reset to 0, snapshot offsets are the dedup
// horizon. ANY error (load failure, offset count mismatch — validated before
// mutating state) leaves the pipeline crashed.
func (p *Pipeline) Restore() error { return errors.New("TODO: implement Restore") }

// ReplayFromSource re-delivers retained source-log events past the snapshot
// cut; idempotent (already-seen pending barriers/buffered records skipped).
func (p *Pipeline) ReplayFromSource() error {
	return errors.New("TODO: implement ReplayFromSource")
}

// Outputs returns sink emissions in emission order (copy).
func (p *Pipeline) Outputs() []Output { return append([]Output(nil), p.outputs...) }

// Totals returns a copy of current per-key sums.
func (p *Pipeline) Totals() map[string]int64 {
	out := make(map[string]int64, len(p.totals))
	for k, v := range p.totals {
		out[k] = v
	}
	return out
}

// Counts returns a copy of current per-key counts.
func (p *Pipeline) Counts() map[string]int64 {
	out := make(map[string]int64, len(p.counts))
	for k, v := range p.counts {
		out[k] = v
	}
	return out
}

// CommittedOffsets returns per-input offsets of the last completed snapshot.
func (p *Pipeline) CommittedOffsets() []int64 { return make([]int64, p.numInputs) }

// LastCompletedBarrier returns the last completed barrier id, or 0.
func (p *Pipeline) LastCompletedBarrier() uint64 { return 0 }
