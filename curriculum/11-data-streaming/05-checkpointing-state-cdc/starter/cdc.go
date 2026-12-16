package checkpointing

import "errors"

// Op is a CDC operation kind.
type Op uint8

const (
	OpInsert Op = iota + 1
	OpUpdate
	OpDelete
)

func (o Op) String() string {
	switch o {
	case OpInsert:
		return "insert"
	case OpUpdate:
		return "update"
	case OpDelete:
		return "delete"
	default:
		return "unknown"
	}
}

// ChangeEvent is one ordered WAL entry; LSNs start at 1 and strictly
// increase; Value is ignored for OpDelete.
type ChangeEvent struct {
	LSN   uint64
	Op    Op
	Key   string
	Value int64
}

// WriteWAL writes events as framed records: uint32 len || payload || uint32
// CRC32. Reject LSN 0, non-strictly-increasing LSNs, and events whose
// encoded payload exceeds the record size limit ReadWAL enforces.
func WriteWAL(path string, events []ChangeEvent) error {
	return errors.New("TODO: implement WriteWAL")
}

// ReadWAL returns the valid prefix of a WAL; a torn/corrupt tail stops cleanly.
func ReadWAL(path string) ([]ChangeEvent, error) {
	return nil, errors.New("TODO: implement ReadWAL")
}

// MaterializedView is the downstream key/value view; Apply is idempotent under replay.
type MaterializedView struct {
	data        map[string]int64
	lastApplied uint64
}

// NewMaterializedView returns an empty view with LastApplied == 0.
func NewMaterializedView() *MaterializedView {
	return &MaterializedView{data: map[string]int64{}}
}

// Apply applies ev iff ev.LSN > lastApplied; Insert/Update set, Delete removes.
func (v *MaterializedView) Apply(ev ChangeEvent) bool { return false }

// Get returns the current value for key, if present.
func (v *MaterializedView) Get(key string) (int64, bool) { return 0, false }

// Len returns the number of live keys.
func (v *MaterializedView) Len() int { return 0 }

// Snapshot returns a copy of the materialized map.
func (v *MaterializedView) Snapshot() map[string]int64 { return map[string]int64{} }

// LastApplied returns the highest applied LSN (0 if none).
func (v *MaterializedView) LastApplied() uint64 { return 0 }

// SaveCheckpoint atomically persists data + lastApplied (CRC-framed) to path.
func (v *MaterializedView) SaveCheckpoint(path string) error {
	return errors.New("TODO: implement SaveCheckpoint")
}

// LoadCheckpoint loads a saved view; missing file -> empty view, nil error.
func LoadCheckpoint(path string) (*MaterializedView, error) {
	return nil, errors.New("TODO: implement LoadCheckpoint")
}

// Tailer streams a WAL into a MaterializedView from its checkpointed LSN.
type Tailer struct{ view *MaterializedView }

// NewTailer wraps view (nil starts empty).
func NewTailer(view *MaterializedView) *Tailer {
	if view == nil {
		view = NewMaterializedView()
	}
	return &Tailer{view: view}
}

// View returns the underlying view.
func (t *Tailer) View() *MaterializedView { return t.view }

// LastLSN returns the view's last applied LSN.
func (t *Tailer) LastLSN() uint64 { return 0 }

// CatchUp applies all WAL events newer than the view's last applied LSN.
func (t *Tailer) CatchUp(path string) (int, error) {
	return 0, errors.New("TODO: implement CatchUp")
}

// Checkpoint persists the view to path.
func (t *Tailer) Checkpoint(path string) error {
	return errors.New("TODO: implement Checkpoint")
}
