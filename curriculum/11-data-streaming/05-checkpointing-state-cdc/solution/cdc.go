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

// Op is a change-data-capture operation kind.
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
		return fmt.Sprintf("op(%d)", uint8(o))
	}
}

func (o Op) valid() bool { return o == OpInsert || o == OpUpdate || o == OpDelete }

// ChangeEvent is one ordered WAL entry. LSNs start at 1 and strictly
// increase along the WAL (LSN 0 is never valid); Value is ignored for
// OpDelete.
type ChangeEvent struct {
	LSN   uint64
	Op    Op
	Key   string
	Value int64
}

const maxRecordPayload = 1 << 20

// WAL framing per record: uint32 payloadLen || payload || uint32 CRC32(payload),
// payload = LSN u64 || op byte || value i64 || keyLen u32 || key bytes
// (all integers big-endian).
func encodeEvent(ev ChangeEvent) []byte {
	var payload bytes.Buffer
	writeU64(&payload, ev.LSN)
	payload.WriteByte(byte(ev.Op))
	writeI64(&payload, ev.Value)
	writeKey(&payload, ev.Key)
	var buf bytes.Buffer
	writeU32(&buf, uint32(payload.Len()))
	buf.Write(payload.Bytes())
	writeU32(&buf, crc32.ChecksumIEEE(payload.Bytes()))
	return buf.Bytes()
}

func decodeEventPayload(payload []byte) (ChangeEvent, bool) {
	if len(payload) < 8+1+8+4 {
		return ChangeEvent{}, false
	}
	ev := ChangeEvent{
		LSN: binary.BigEndian.Uint64(payload[0:8]),
		Op:  Op(payload[8]),
	}
	ev.Value = int64(binary.BigEndian.Uint64(payload[9:17]))
	keyLen := int(binary.BigEndian.Uint32(payload[17:21]))
	if !ev.Op.valid() || keyLen < 0 || 21+keyLen != len(payload) {
		return ChangeEvent{}, false
	}
	ev.Key = string(payload[21:])
	if ev.Key == "" {
		return ChangeEvent{}, false
	}
	return ev, true
}

// WriteWAL writes events to path as a framed WAL (replacing any existing
// file), fsynced before returning. Events must have a valid Op, a
// non-empty Key, and LSNs that start at 1 and strictly increase (LSN 0 and
// non-increasing sequences are rejected). An event whose encoded payload
// exceeds maxRecordPayload is rejected rather than written as a record
// ReadWAL would silently drop.
func WriteWAL(path string, events []ChangeEvent) error {
	var buf bytes.Buffer
	var prevLSN uint64
	for i, ev := range events {
		if !ev.Op.valid() {
			return fmt.Errorf("checkpointing: event %d has invalid op %v", i, ev.Op)
		}
		if ev.Key == "" {
			return fmt.Errorf("checkpointing: event %d (LSN %d) has empty key", i, ev.LSN)
		}
		if ev.LSN == 0 {
			return fmt.Errorf("checkpointing: event %d has LSN 0 (LSNs start at 1)", i)
		}
		if i > 0 && ev.LSN <= prevLSN {
			return fmt.Errorf("checkpointing: event %d LSN %d does not strictly increase (previous %d)", i, ev.LSN, prevLSN)
		}
		// Encoded payload: LSN u64 || op byte || value i64 || keyLen u32 || key.
		if payloadLen := 8 + 1 + 8 + 4 + len(ev.Key); payloadLen > maxRecordPayload {
			return fmt.Errorf("checkpointing: event %d (LSN %d) encoded payload %d bytes exceeds limit %d", i, ev.LSN, payloadLen, maxRecordPayload)
		}
		prevLSN = ev.LSN
		buf.Write(encodeEvent(ev))
	}
	if dir := filepath.Dir(path); dir != "" && dir != "." {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			return err
		}
	}
	return writeAtomic(path, buf.Bytes())
}

// ReadWAL reads a framed WAL and returns its valid prefix. A torn or corrupt
// tail (truncated length/payload/CRC, CRC mismatch, malformed payload) stops
// the read cleanly: the prefix is returned with a nil error. A missing or
// unreadable file is an error.
func ReadWAL(path string) ([]ChangeEvent, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var events []ChangeEvent
	pos := 0
	for {
		if len(data)-pos < 4 {
			break
		}
		n := int(binary.BigEndian.Uint32(data[pos:]))
		if n < 0 || n > maxRecordPayload || len(data)-pos < 4+n+4 {
			break
		}
		payload := data[pos+4 : pos+4+n]
		crc := binary.BigEndian.Uint32(data[pos+4+n:])
		if crc32.ChecksumIEEE(payload) != crc {
			break
		}
		ev, ok := decodeEventPayload(payload)
		if !ok {
			break
		}
		events = append(events, ev)
		pos += 4 + n + 4
	}
	return events, nil
}

// MaterializedView is the downstream key/value view maintained by applying
// CDC events in LSN order. Apply is idempotent under replay: events with
// LSN <= LastApplied are skipped.
type MaterializedView struct {
	data        map[string]int64
	lastApplied uint64
}

// NewMaterializedView returns an empty view with LastApplied == 0.
func NewMaterializedView() *MaterializedView {
	return &MaterializedView{data: map[string]int64{}}
}

// Apply applies one event if its LSN is newer than everything applied so
// far, returning true. Insert/Update set key=strVal (insert over an existing
// key behaves as update); Delete removes the key (a missing key is fine).
// Duplicate/stale LSNs and invalid events return false and change nothing.
func (v *MaterializedView) Apply(ev ChangeEvent) bool {
	if v == nil || ev.LSN <= v.lastApplied || ev.Key == "" || !ev.Op.valid() {
		return false
	}
	if v.data == nil {
		v.data = map[string]int64{}
	}
	switch ev.Op {
	case OpInsert, OpUpdate:
		v.data[ev.Key] = ev.Value
	case OpDelete:
		delete(v.data, ev.Key)
	}
	v.lastApplied = ev.LSN
	return true
}

// Get returns the current value for key, if present.
func (v *MaterializedView) Get(key string) (int64, bool) {
	if v == nil {
		return 0, false
	}
	val, ok := v.data[key]
	return val, ok
}

// Len returns the number of live keys.
func (v *MaterializedView) Len() int {
	if v == nil {
		return 0
	}
	return len(v.data)
}

// Snapshot returns a copy of the materialized key/value map.
func (v *MaterializedView) Snapshot() map[string]int64 {
	out := make(map[string]int64, len(v.data))
	for k, val := range v.data {
		out[k] = val
	}
	return out
}

// LastApplied returns the highest applied LSN (0 if none).
func (v *MaterializedView) LastApplied() uint64 {
	if v == nil {
		return 0
	}
	return v.lastApplied
}

// SaveCheckpoint atomically persists the view (lastApplied + entries),
// framed with a CRC32, to path.
func (v *MaterializedView) SaveCheckpoint(path string) error {
	if v == nil {
		return errors.New("checkpointing: nil view")
	}
	keys := make([]string, 0, len(v.data))
	for k := range v.data {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	var buf bytes.Buffer
	writeU64(&buf, v.lastApplied)
	writeU32(&buf, uint32(len(keys)))
	for _, k := range keys {
		writeKey(&buf, k)
		writeI64(&buf, v.data[k])
	}
	if dir := filepath.Dir(path); dir != "" && dir != "." {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			return err
		}
	}
	return writeAtomic(path, frame("CDCVMV01", buf.Bytes()))
}

// LoadCheckpoint loads a view saved by SaveCheckpoint. A missing file yields
// an empty view and a nil error; a corrupt file yields an error.
func LoadCheckpoint(path string) (*MaterializedView, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		if os.IsNotExist(err) {
			return NewMaterializedView(), nil
		}
		return nil, err
	}
	payload, err := unframe("CDCVMV01", data)
	if err != nil {
		return nil, err
	}
	r := &payloadReader{data: payload}
	v := &MaterializedView{data: map[string]int64{}}
	v.lastApplied = r.u64()
	n := r.u32()
	for i := uint32(0); i < n && r.err == nil; i++ {
		k := r.key()
		val := r.i64()
		if r.err == nil {
			v.data[k] = val
		}
	}
	if err := r.done(); err != nil {
		return nil, err
	}
	return v, nil
}

// Tailer streams a WAL into a MaterializedView, resuming from the view's
// checkpointed LSN: events at or below LastApplied are skipped, so CatchUp
// after a restart applies only the unseen suffix.
type Tailer struct{ view *MaterializedView }

// NewTailer wraps view (a nil view starts empty).
func NewTailer(view *MaterializedView) *Tailer {
	if view == nil {
		view = NewMaterializedView()
	}
	return &Tailer{view: view}
}

// View returns the underlying materialized view.
func (t *Tailer) View() *MaterializedView { return t.view }

// LastLSN returns the view's last applied LSN.
func (t *Tailer) LastLSN() uint64 { return t.view.LastApplied() }

// CatchUp reads the WAL at path and applies every event newer than the
// view's last applied LSN, in WAL order. Returns how many events were newly
// applied. A torn WAL tail simply ends the catch-up at the last valid
// record (see ReadWAL).
func (t *Tailer) CatchUp(path string) (int, error) {
	events, err := ReadWAL(path)
	if err != nil {
		return 0, err
	}
	applied := 0
	for _, ev := range events {
		if t.view.Apply(ev) {
			applied++
		}
	}
	return applied, nil
}

// Checkpoint persists the view's data + last applied LSN to path.
func (t *Tailer) Checkpoint(path string) error { return t.view.SaveCheckpoint(path) }
