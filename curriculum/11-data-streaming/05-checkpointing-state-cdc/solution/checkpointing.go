// Package checkpointing implements a deterministic, synchronous simulation
// of Chandy-Lamport barrier checkpointing for a stateful stream operator,
// plus an ordered change-data-capture (CDC) WAL tailer. No goroutines, no
// network, stdlib only: every method drives processing to completion before
// returning, so crash/restore/replay sequences are fully reproducible.
package checkpointing

import (
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"hash/crc32"
	"os"
	"path/filepath"
	"sort"
)

// ErrCrashed is returned by SendRecord/InjectBarrier/ReplayFromSource
// between Crash and a successful Restore.
var ErrCrashed = errors.New("checkpointing: pipeline has crashed; call Restore")

// ErrCorruptData is returned (wrapped) when a snapshot or checkpoint file
// fails magic/length/CRC validation.
var ErrCorruptData = errors.New("checkpointing: corrupt data")

// Output is one sink emission: the running per-key aggregate after a record.
type Output struct {
	Key   string
	Total int64
	Count int64
}

// Snapshot is the durable state captured atomically at a completed barrier:
// operator aggregates, the committed sink outputs up to the cut, and the
// per-input source offsets included in the cut (next offset to replay).
type Snapshot struct {
	BarrierID uint64
	Totals    map[string]int64
	Counts    map[string]int64
	Offsets   []int64
	Outputs   []Output
}

func cloneSnapshot(s *Snapshot) *Snapshot {
	if s == nil {
		return nil
	}
	out := &Snapshot{BarrierID: s.BarrierID}
	out.Totals = make(map[string]int64, len(s.Totals))
	for k, v := range s.Totals {
		out.Totals[k] = v
	}
	out.Counts = make(map[string]int64, len(s.Counts))
	for k, v := range s.Counts {
		out.Counts[k] = v
	}
	out.Offsets = append([]int64(nil), s.Offsets...)
	out.Outputs = append([]Output(nil), s.Outputs...)
	return out
}

// StateBackend persists snapshots atomically (all-or-nothing).
type StateBackend interface {
	SaveSnapshot(s *Snapshot) error
	// LoadSnapshot returns (nil, false, nil) when no snapshot exists.
	LoadSnapshot() (*Snapshot, bool, error)
}

const snapshotFileName = "snapshot.bin"

// FileBackend stores one snapshot as <dir>/snapshot.bin, written via
// write-temp + fsync + rename + dir-fsync, framed with a CRC32.
type FileBackend struct {
	dir string
}

// NewFileBackend creates a backend rooted at dir (created on first save).
func NewFileBackend(dir string) *FileBackend { return &FileBackend{dir: dir} }

// validateSnapshotKeySets rejects snapshots whose Totals and Counts key
// sets differ: the two maps are updated together per record, so asymmetry
// means the snapshot is malformed and must not be persisted.
func validateSnapshotKeySets(s *Snapshot) error {
	if len(s.Totals) != len(s.Counts) {
		return fmt.Errorf("checkpointing: snapshot Totals has %d keys but Counts has %d", len(s.Totals), len(s.Counts))
	}
	for k := range s.Totals {
		if _, ok := s.Counts[k]; !ok {
			return fmt.Errorf("checkpointing: snapshot key %q missing from Counts", k)
		}
	}
	return nil
}

// SaveSnapshot atomically replaces the stored snapshot. Snapshots with
// asymmetric Totals/Counts key sets are rejected.
func (b *FileBackend) SaveSnapshot(s *Snapshot) error {
	if b == nil || b.dir == "" {
		return errors.New("checkpointing: FileBackend has no directory")
	}
	if s == nil {
		return errors.New("checkpointing: nil snapshot")
	}
	if err := validateSnapshotKeySets(s); err != nil {
		return err
	}
	if err := os.MkdirAll(b.dir, 0o755); err != nil {
		return err
	}
	return writeAtomic(filepath.Join(b.dir, snapshotFileName), encodeSnapshot(s))
}

// LoadSnapshot loads the stored snapshot, rejecting corrupt/truncated files.
func (b *FileBackend) LoadSnapshot() (*Snapshot, bool, error) {
	if b == nil || b.dir == "" {
		return nil, false, errors.New("checkpointing: FileBackend has no directory")
	}
	data, err := os.ReadFile(filepath.Join(b.dir, snapshotFileName))
	if err != nil {
		if os.IsNotExist(err) {
			return nil, false, nil
		}
		return nil, false, err
	}
	snap, err := decodeSnapshot(data)
	if err != nil {
		return nil, true, err
	}
	return snap, true, nil
}

// memBackend is used when NewPipeline receives a nil backend.
type memBackend struct{ snap *Snapshot }

func (m *memBackend) SaveSnapshot(s *Snapshot) error { m.snap = cloneSnapshot(s); return nil }
func (m *memBackend) LoadSnapshot() (*Snapshot, bool, error) {
	if m.snap == nil {
		return nil, false, nil
	}
	return cloneSnapshot(m.snap), true, nil
}

// ---- binary framing: magic(8) || uint32 payloadLen || payload || uint32 CRC32(payload) ----

func frame(magic string, payload []byte) []byte {
	var buf bytes.Buffer
	buf.WriteString(magic)
	_ = binary.Write(&buf, binary.BigEndian, uint32(len(payload)))
	buf.Write(payload)
	_ = binary.Write(&buf, binary.BigEndian, crc32.ChecksumIEEE(payload))
	return buf.Bytes()
}

func unframe(magic string, data []byte) ([]byte, error) {
	const hdr = 8 + 4
	if len(data) < hdr+4 {
		return nil, fmt.Errorf("%w: too short (%d bytes)", ErrCorruptData, len(data))
	}
	if string(data[:8]) != magic {
		return nil, fmt.Errorf("%w: bad magic", ErrCorruptData)
	}
	n := binary.BigEndian.Uint32(data[8:hdr])
	if uint64(len(data)) != uint64(hdr)+uint64(n)+4 {
		return nil, fmt.Errorf("%w: length mismatch", ErrCorruptData)
	}
	payload := data[hdr : hdr+int(n)]
	want := binary.BigEndian.Uint32(data[hdr+int(n):])
	if crc32.ChecksumIEEE(payload) != want {
		return nil, fmt.Errorf("%w: CRC mismatch", ErrCorruptData)
	}
	return payload, nil
}

func writeU32(buf *bytes.Buffer, v uint32) { _ = binary.Write(buf, binary.BigEndian, v) }
func writeU64(buf *bytes.Buffer, v uint64) { _ = binary.Write(buf, binary.BigEndian, v) }
func writeI64(buf *bytes.Buffer, v int64)  { _ = binary.Write(buf, binary.BigEndian, v) }
func writeKey(buf *bytes.Buffer, k string) {
	writeU32(buf, uint32(len(k)))
	buf.WriteString(k)
}

// payloadReader is a cursor over a framed payload; any overrun is corruption.
type payloadReader struct {
	data []byte
	pos  int
	err  error
}

func (r *payloadReader) u32() uint32 {
	if r.err != nil {
		return 0
	}
	if r.pos+4 > len(r.data) {
		r.err = fmt.Errorf("%w: truncated uint32", ErrCorruptData)
		return 0
	}
	v := binary.BigEndian.Uint32(r.data[r.pos:])
	r.pos += 4
	return v
}
func (r *payloadReader) u64() uint64 {
	if r.err != nil {
		return 0
	}
	if r.pos+8 > len(r.data) {
		r.err = fmt.Errorf("%w: truncated uint64", ErrCorruptData)
		return 0
	}
	v := binary.BigEndian.Uint64(r.data[r.pos:])
	r.pos += 8
	return v
}
func (r *payloadReader) i64() int64 { return int64(r.u64()) }
func (r *payloadReader) key() string {
	n := int(r.u32())
	if r.err != nil {
		return ""
	}
	if n < 0 || r.pos+n > len(r.data) {
		r.err = fmt.Errorf("%w: truncated key", ErrCorruptData)
		return ""
	}
	s := string(r.data[r.pos : r.pos+n])
	r.pos += n
	return s
}
func (r *payloadReader) done() error {
	if r.err != nil {
		return r.err
	}
	if r.pos != len(r.data) {
		return fmt.Errorf("%w: trailing bytes", ErrCorruptData)
	}
	return nil
}

func encodeSnapshot(s *Snapshot) []byte {
	var buf bytes.Buffer
	writeU64(&buf, s.BarrierID)
	writeU32(&buf, uint32(len(s.Offsets)))
	for _, o := range s.Offsets {
		writeI64(&buf, o)
	}
	keys := make([]string, 0, len(s.Totals))
	for k := range s.Totals {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	writeU32(&buf, uint32(len(keys)))
	for _, k := range keys {
		writeKey(&buf, k)
		writeI64(&buf, s.Totals[k])
		writeI64(&buf, s.Counts[k])
	}
	writeU32(&buf, uint32(len(s.Outputs)))
	for _, o := range s.Outputs {
		writeKey(&buf, o.Key)
		writeI64(&buf, o.Total)
		writeI64(&buf, o.Count)
	}
	return frame("CKPTSNAP", buf.Bytes())
}

func decodeSnapshot(data []byte) (*Snapshot, error) {
	payload, err := unframe("CKPTSNAP", data)
	if err != nil {
		return nil, err
	}
	r := &payloadReader{data: payload}
	snap := &Snapshot{
		BarrierID: r.u64(),
		Totals:    map[string]int64{},
		Counts:    map[string]int64{},
	}
	nOff := r.u32()
	for i := uint32(0); i < nOff && r.err == nil; i++ {
		o := r.i64()
		if r.err == nil && o < 0 {
			return nil, fmt.Errorf("%w: negative offset %d", ErrCorruptData, o)
		}
		snap.Offsets = append(snap.Offsets, o)
	}
	nKeys := r.u32()
	for i := uint32(0); i < nKeys && r.err == nil; i++ {
		k := r.key()
		total := r.i64()
		count := r.i64()
		if r.err == nil {
			snap.Totals[k] = total
			snap.Counts[k] = count
		}
	}
	nOut := r.u32()
	for i := uint32(0); i < nOut && r.err == nil; i++ {
		k := r.key()
		total := r.i64()
		count := r.i64()
		if r.err == nil {
			snap.Outputs = append(snap.Outputs, Output{Key: k, Total: total, Count: count})
		}
	}
	if err := r.done(); err != nil {
		return nil, err
	}
	return snap, nil
}

// writeAtomic writes data to path via temp-file + fsync + rename + dir fsync,
// so a crash mid-write never leaves a torn file at path.
func writeAtomic(path string, data []byte) error {
	dir := filepath.Dir(path)
	tmp, err := os.CreateTemp(dir, ".tmp-*")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	defer os.Remove(tmpName) // no-op after successful rename
	if _, err := tmp.Write(data); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Sync(); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	if err := os.Rename(tmpName, path); err != nil {
		return err
	}
	d, err := os.Open(dir)
	if err != nil {
		return err
	}
	defer d.Close()
	return d.Sync()
}

// ---- Pipeline ----

type logEvent struct {
	barrier   bool
	input     int
	offset    int64
	key       string
	delta     int64
	barrierID uint64
}

type bufferedRecord struct {
	input  int
	offset int64
	key    string
	delta  int64
}

// Pipeline is a Source -> Operator -> Sink simulation over numInputs input
// partitions. The operator maintains per-key running sum/count aggregates
// and emits one Output per processed record. The appended global event log
// (records + barriers, in arrival order) models durable source retention:
// it survives Crash and is what ReplayFromSource re-delivers after Restore.
type Pipeline struct {
	backend   StateBackend
	numInputs int

	log        []logEvent
	sourceNext []int64
	processed  []int64 // per-input prefix length included in operator state

	totals  map[string]int64
	counts  map[string]int64
	outputs []Output

	crashed bool

	pending      bool
	pendingID    uint64
	barrierSeen  []bool
	barrierCount int
	buffered     []bufferedRecord

	lastCompleted uint64
	hasCompleted  bool
	lastSnapshot  *Snapshot
}

// NewPipeline creates a pipeline with numInputs independent input partitions
// (numInputs < 1 is treated as 1). A nil backend uses a volatile in-memory
// backend (snapshots survive Crash/Restore within this process only).
func NewPipeline(backend StateBackend, numInputs int) *Pipeline {
	if numInputs < 1 {
		numInputs = 1
	}
	if backend == nil {
		backend = &memBackend{}
	}
	return &Pipeline{
		backend:     backend,
		numInputs:   numInputs,
		sourceNext:  make([]int64, numInputs),
		processed:   make([]int64, numInputs),
		totals:      map[string]int64{},
		counts:      map[string]int64{},
		barrierSeen: make([]bool, numInputs),
	}
}

// SendRecord appends a record to the source log of one input (assigning the
// next per-input offset) and delivers it synchronously to the operator.
// If a barrier is pending and this input already delivered it, the record is
// buffered (excluded from that checkpoint's cut) until alignment completes.
// Records re-sent after Restore on a fresh pipeline whose assigned offset is
// already inside the restored snapshot are deduplicated (skipped).
func (p *Pipeline) SendRecord(input int, key string, delta int64) error {
	if p.crashed {
		return ErrCrashed
	}
	if input < 0 || input >= p.numInputs {
		return fmt.Errorf("checkpointing: input %d out of range [0,%d)", input, p.numInputs)
	}
	if key == "" {
		return errors.New("checkpointing: empty key")
	}
	offset := p.sourceNext[input]
	p.sourceNext[input]++
	ev := logEvent{input: input, offset: offset, key: key, delta: delta}
	p.log = append(p.log, ev)
	p.deliverRecord(ev)
	return nil
}

// InjectBarrier delivers a barrier with the given id on one input. When all
// inputs have delivered the same id, the operator snapshots state (excluding
// buffered post-barrier records), persists it via the backend, commits the
// sink outputs up to the cut, then releases buffered records in arrival
// order. Barrier ids must be strictly increasing across completed barriers;
// a mismatched id while a barrier is pending, or a duplicate delivery on the
// same input, is an error. Admissibility is validated BEFORE the barrier is
// appended to the durable source log, so a rejected barrier never enters
// the log and cannot poison Crash/Restore/ReplayFromSource. Exception: if
// the snapshot save failed while this barrier was pending-complete (all
// inputs delivered, checkpoint not committed), re-delivering the same id
// on an already-seen input retries the save instead of erroring.
func (p *Pipeline) InjectBarrier(input int, id uint64) error {
	if p.crashed {
		return ErrCrashed
	}
	if input < 0 || input >= p.numInputs {
		return fmt.Errorf("checkpointing: input %d out of range [0,%d)", input, p.numInputs)
	}
	retry, err := p.validateBarrier(input, id)
	if err != nil {
		return err
	}
	if !retry {
		p.log = append(p.log, logEvent{barrier: true, input: input, barrierID: id})
	}
	return p.deliverBarrier(input, id)
}

// validateBarrier reports whether a barrier delivery on input with the
// given id is admissible against current alignment state. retry is true
// only for the snapshot-save-failure case: a barrier is pending-complete
// (all inputs seen, not yet completed) and this id is re-delivered on an
// already-seen input, so completion (the save) should be retried.
func (p *Pipeline) validateBarrier(input int, id uint64) (retry bool, err error) {
	if p.hasCompleted && id <= p.lastCompleted {
		return false, fmt.Errorf("checkpointing: stale barrier %d (last completed %d)", id, p.lastCompleted)
	}
	if p.pending {
		if id != p.pendingID {
			return false, fmt.Errorf("checkpointing: barrier %d does not match pending barrier %d", id, p.pendingID)
		}
		if p.barrierSeen[input] {
			if p.barrierCount == p.numInputs {
				return true, nil // pending-complete: retry the snapshot save
			}
			return false, fmt.Errorf("checkpointing: duplicate barrier %d on input %d", id, input)
		}
	}
	return false, nil
}

func (p *Pipeline) deliverRecord(ev logEvent) {
	if ev.offset < p.processed[ev.input] {
		return // already included in the restored snapshot: deduplicate
	}
	if p.pending && p.barrierSeen[ev.input] {
		p.buffered = append(p.buffered, bufferedRecord{input: ev.input, offset: ev.offset, key: ev.key, delta: ev.delta})
		return
	}
	p.processRecord(ev)
}

func (p *Pipeline) processRecord(ev logEvent) {
	p.totals[ev.key] += ev.delta
	p.counts[ev.key]++
	p.outputs = append(p.outputs, Output{Key: ev.key, Total: p.totals[ev.key], Count: p.counts[ev.key]})
	p.processed[ev.input] = ev.offset + 1
}

func (p *Pipeline) deliverBarrier(input int, id uint64) error {
	retry, err := p.validateBarrier(input, id)
	if err != nil {
		return err
	}
	if retry {
		// Alignment already fully arrived; only the snapshot save failed.
		// Retry completion without double-counting this input.
		return p.completeCheckpoint()
	}
	if !p.pending {
		p.pending = true
		p.pendingID = id
		for i := range p.barrierSeen {
			p.barrierSeen[i] = false
		}
		p.barrierCount = 0
	}
	p.barrierSeen[input] = true
	p.barrierCount++
	if p.barrierCount == p.numInputs {
		return p.completeCheckpoint()
	}
	return nil
}

func (p *Pipeline) completeCheckpoint() error {
	snap := &Snapshot{
		BarrierID: p.pendingID,
		Totals:    cloneTotals(p.totals),
		Counts:    cloneTotals(p.counts),
		Offsets:   append([]int64(nil), p.processed...),
		Outputs:   append([]Output(nil), p.outputs...),
	}
	if err := p.backend.SaveSnapshot(snap); err != nil {
		return err // checkpoint not committed; buffered records stay buffered
	}
	p.lastSnapshot = cloneSnapshot(snap)
	p.lastCompleted = snap.BarrierID
	p.hasCompleted = true
	p.pending = false
	p.barrierCount = 0
	for i := range p.barrierSeen {
		p.barrierSeen[i] = false
	}
	buffered := p.buffered
	p.buffered = nil
	for _, r := range buffered {
		p.processRecord(logEvent{input: r.input, offset: r.offset, key: r.key, delta: r.delta})
	}
	return nil
}

func cloneTotals(m map[string]int64) map[string]int64 {
	out := make(map[string]int64, len(m))
	for k, v := range m {
		out[k] = v
	}
	return out
}

// Crash discards all volatile state: operator aggregates and any sink
// outputs emitted after the last completed snapshot (the transactional sink
// rolls back to the committed outputs). The durable source log and the
// persisted snapshot survive, modeling source retention + the state backend.
// SendRecord/InjectBarrier/ReplayFromSource fail with ErrCrashed until
// Restore succeeds. Rollback uses this instance's in-memory lastSnapshot
// (not a backend load), so it assumes a single pipeline owner per backend:
// a snapshot completed by another instance over the same backend is only
// picked up by this instance's Restore, not by its Crash.
func (p *Pipeline) Crash() {
	p.totals = map[string]int64{}
	p.counts = map[string]int64{}
	if p.lastSnapshot != nil {
		p.outputs = append([]Output(nil), p.lastSnapshot.Outputs...)
	} else {
		p.outputs = nil
	}
	p.processed = make([]int64, p.numInputs)
	p.buffered = nil
	p.pending = false
	p.barrierCount = 0
	for i := range p.barrierSeen {
		p.barrierSeen[i] = false
	}
	p.crashed = true
}

// Restore reloads the last persisted snapshot (or the empty initial state if
// none exists) and re-arms the pipeline at the snapshot's per-input offsets.
// The send-side source counters (sourceNext) reset to 0; the snapshot
// offsets become the dedup horizon (processed), so manually re-sent records
// are assigned offsets from the stream start and skipped while below it.
// It does not replay by itself: call ReplayFromSource to re-deliver retained
// source-log events past the snapshot, or re-send records manually on this
// (or a fresh) pipeline — both are deduplicated against the snapshot cut.
// ANY Restore error (load failure, offset/input-count mismatch) leaves the
// pipeline crashed: validation happens before any state is mutated, and
// the crashed flag is set on every error path.
func (p *Pipeline) Restore() error {
	snap, found, err := p.backend.LoadSnapshot()
	if err != nil {
		p.crashed = true
		return err
	}
	if found && snap != nil && len(snap.Offsets) != p.numInputs {
		p.crashed = true
		return fmt.Errorf("checkpointing: snapshot has %d offsets, pipeline has %d inputs", len(snap.Offsets), p.numInputs)
	}
	p.totals = map[string]int64{}
	p.counts = map[string]int64{}
	p.outputs = nil
	p.processed = make([]int64, p.numInputs)
	p.sourceNext = make([]int64, p.numInputs)
	p.hasCompleted = false
	p.lastCompleted = 0
	p.lastSnapshot = nil
	if found && snap != nil {
		for k, v := range snap.Totals {
			p.totals[k] = v
		}
		for k, v := range snap.Counts {
			p.counts[k] = v
		}
		p.outputs = append([]Output(nil), snap.Outputs...)
		copy(p.processed, snap.Offsets)
		// sourceNext stays 0: manually re-sent records are assigned offsets
		// from the stream start and deduplicated against `processed`;
		// ReplayFromSource instead re-delivers stored offsets and advances it.
		p.lastCompleted = snap.BarrierID
		p.hasCompleted = true
		p.lastSnapshot = cloneSnapshot(snap)
	}
	p.buffered = nil
	p.pending = false
	p.barrierCount = 0
	for i := range p.barrierSeen {
		p.barrierSeen[i] = false
	}
	p.crashed = false
	return nil
}

// alreadyBuffered reports whether a post-barrier record with this
// (input, offset) is already buffered by the pending alignment, so a
// repeated replay does not buffer it twice.
func (p *Pipeline) alreadyBuffered(input int, offset int64) bool {
	for _, r := range p.buffered {
		if r.input == input && r.offset == offset {
			return true
		}
	}
	return false
}

// ReplayFromSource re-delivers retained source-log events (records and
// barriers, in original arrival order) that are not already included in the
// restored snapshot, regenerating exactly the post-snapshot processing —
// including re-running any barrier alignment that was in flight at crash
// time. Call after Restore on the crashed instance; do not also manually
// re-send those records (use one recovery path per instance). Replay is
// idempotent: barriers already completed, already seen in the current
// pending alignment, or already buffered records are skipped, so a second
// ReplayFromSource (or one retrying a barrier whose snapshot save failed
// during an earlier replay) is not an error and does not double-apply.
func (p *Pipeline) ReplayFromSource() error {
	if p.crashed {
		return ErrCrashed
	}
	for _, ev := range p.log {
		if ev.barrier {
			if p.hasCompleted && ev.barrierID <= p.lastCompleted {
				continue // already completed before the crash
			}
			if p.pending && ev.barrierID == p.pendingID {
				if p.barrierCount == p.numInputs {
					// Pending-complete: an earlier save attempt failed.
					// Retry completion now instead of treating the
					// re-delivered barrier as a duplicate.
					if err := p.completeCheckpoint(); err != nil {
						return err
					}
					continue
				}
				if p.barrierSeen[ev.input] {
					continue // already reflected in current pending state
				}
			}
			if err := p.deliverBarrier(ev.input, ev.barrierID); err != nil {
				return err
			}
			continue
		}
		if ev.offset+1 > p.sourceNext[ev.input] {
			p.sourceNext[ev.input] = ev.offset + 1
		}
		if ev.offset < p.processed[ev.input] {
			continue // inside the snapshot cut: deduplicated
		}
		if p.pending && p.barrierSeen[ev.input] && p.alreadyBuffered(ev.input, ev.offset) {
			continue // already buffered by the pending alignment (repeat replay)
		}
		p.deliverRecord(ev)
	}
	return nil
}

// Outputs returns a copy of the sink emissions in emission order. After
// Crash (before Restore/Replay) this is exactly the committed outputs of
// the last completed snapshot.
func (p *Pipeline) Outputs() []Output { return append([]Output(nil), p.outputs...) }

// Totals returns a copy of the current per-key sums.
func (p *Pipeline) Totals() map[string]int64 { return cloneTotals(p.totals) }

// Counts returns a copy of the current per-key record counts.
func (p *Pipeline) Counts() map[string]int64 { return cloneTotals(p.counts) }

// CommittedOffsets returns the per-input offsets of the last completed
// snapshot (next offset to replay per input), or zeros if none completed.
func (p *Pipeline) CommittedOffsets() []int64 {
	if p.lastSnapshot != nil {
		return append([]int64(nil), p.lastSnapshot.Offsets...)
	}
	return make([]int64, p.numInputs)
}

// LastCompletedBarrier returns the id of the last completed barrier, or 0.
func (p *Pipeline) LastCompletedBarrier() uint64 { return p.lastCompleted }
