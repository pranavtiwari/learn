package checkpointing

import (
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func mustSend(t *testing.T, p *Pipeline, in int, key string, d int64) {
	t.Helper()
	if err := p.SendRecord(in, key, d); err != nil {
		t.Fatalf("SendRecord(%d,%q,%d): %v", in, key, d, err)
	}
}
func mustBarrier(t *testing.T, p *Pipeline, in int, id uint64) {
	t.Helper()
	if err := p.InjectBarrier(in, id); err != nil {
		t.Fatalf("InjectBarrier(%d,%d): %v", in, id, err)
	}
}
func barrierAll(t *testing.T, p *Pipeline, n int, id uint64) {
	t.Helper()
	for i := 0; i < n; i++ {
		mustBarrier(t, p, i, id)
	}
}
func assertOutputs(t *testing.T, p *Pipeline, want []Output) {
	t.Helper()
	got := p.Outputs()
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("Outputs()\n got: %v\nwant: %v", got, want)
	}
}
func assertSameOutputs(t *testing.T, a, b *Pipeline) {
	t.Helper()
	if !reflect.DeepEqual(a.Outputs(), b.Outputs()) {
		t.Fatalf("outputs differ\n crashed: %v\nbaseline: %v", a.Outputs(), b.Outputs())
	}
	if !reflect.DeepEqual(a.Totals(), b.Totals()) {
		t.Fatalf("totals differ: %v vs %v", a.Totals(), b.Totals())
	}
	if !reflect.DeepEqual(a.CommittedOffsets(), b.CommittedOffsets()) {
		t.Fatalf("offsets differ: %v vs %v", a.CommittedOffsets(), b.CommittedOffsets())
	}
}

func TestNoCrashBaseline(t *testing.T) {
	p := NewPipeline(NewFileBackend(t.TempDir()), 2)
	mustSend(t, p, 0, "a", 10)
	mustSend(t, p, 1, "b", 5)
	mustSend(t, p, 0, "a", 3)
	barrierAll(t, p, 2, 1)
	if got := p.CommittedOffsets(); !reflect.DeepEqual(got, []int64{2, 1}) {
		t.Fatalf("after barrier1 offsets=%v want [2 1]", got)
	}
	mustSend(t, p, 1, "b", 7)
	mustSend(t, p, 0, "a", 1)
	barrierAll(t, p, 2, 2)
	assertOutputs(t, p, []Output{
		{Key: "a", Total: 10, Count: 1},
		{Key: "b", Total: 5, Count: 1},
		{Key: "a", Total: 13, Count: 2},
		{Key: "b", Total: 12, Count: 2},
		{Key: "a", Total: 14, Count: 3},
	})
	if got := p.Totals(); !reflect.DeepEqual(got, map[string]int64{"a": 14, "b": 12}) {
		t.Fatalf("Totals=%v", got)
	}
	if got := p.CommittedOffsets(); !reflect.DeepEqual(got, []int64{3, 2}) {
		t.Fatalf("offsets=%v want [3 2]", got)
	}
	if p.LastCompletedBarrier() != 2 {
		t.Fatalf("LastCompletedBarrier=%d want 2", p.LastCompletedBarrier())
	}
}

func TestCrashBeforeAnySnapshotReplaysIdentically(t *testing.T) {
	scriptPre := func(p *Pipeline) {
		mustSend(t, p, 0, "a", 10)
		mustSend(t, p, 1, "b", 5)
		mustSend(t, p, 0, "a", 3)
	}
	scriptPost := func(p *Pipeline) {
		mustSend(t, p, 1, "b", 7)
		mustSend(t, p, 0, "a", 1)
		barrierAll(t, p, 2, 1)
	}
	baseline := NewPipeline(NewFileBackend(t.TempDir()), 2)
	scriptPre(baseline)
	scriptPost(baseline)

	p := NewPipeline(NewFileBackend(t.TempDir()), 2)
	scriptPre(p)
	p.Crash()
	if len(p.Outputs()) != 0 {
		t.Fatalf("after crash with no snapshot Outputs=%v want empty", p.Outputs())
	}
	if err := p.SendRecord(0, "x", 1); err == nil {
		t.Fatal("SendRecord after Crash must fail until Restore")
	}
	if err := p.Restore(); err != nil {
		t.Fatalf("Restore: %v", err)
	}
	if err := p.ReplayFromSource(); err != nil {
		t.Fatalf("ReplayFromSource: %v", err)
	}
	scriptPost(p)
	assertSameOutputs(t, p, baseline)
}

func TestCrashAfterSnapshotWithPostBarrierRecords(t *testing.T) {
	// Phase A ends with barrier 1 completing; a post-barrier record on
	// input 0 was buffered during alignment, then released & emitted, but
	// is NOT part of snapshot 1. Crash must roll it back and replay must
	// regenerate it exactly once.
	phaseA := func(p *Pipeline) {
		mustSend(t, p, 0, "a", 10)
		mustSend(t, p, 1, "b", 5)
		mustBarrier(t, p, 0, 1)
		mustSend(t, p, 0, "a", 100) // buffered: post-barrier on input 0
		mustSend(t, p, 1, "b", 1)   // pre-barrier on input 1: processed now
		mustSend(t, p, 1, "c", 9)
		mustBarrier(t, p, 1, 1) // completes snapshot 1, releases a+100
	}
	phaseB := func(p *Pipeline) {
		mustSend(t, p, 0, "a", 1)
		mustSend(t, p, 1, "b", 4)
		barrierAll(t, p, 2, 2)
	}
	baseline := NewPipeline(NewFileBackend(t.TempDir()), 2)
	phaseA(baseline)
	phaseB(baseline)

	p := NewPipeline(NewFileBackend(t.TempDir()), 2)
	phaseA(p)
	wantCommitted := baseline.Outputs()[:4] // a10,b5,b6,c9
	p.Crash()
	if got := p.Outputs(); !reflect.DeepEqual(got, wantCommitted) {
		t.Fatalf("post-crash committed outputs=%v want %v", got, wantCommitted)
	}
	if err := p.Restore(); err != nil {
		t.Fatalf("Restore: %v", err)
	}
	if got := p.CommittedOffsets(); !reflect.DeepEqual(got, []int64{1, 3}) {
		t.Fatalf("restored offsets=%v want [1 3]", got)
	}
	if err := p.ReplayFromSource(); err != nil {
		t.Fatalf("ReplayFromSource: %v", err)
	}
	// Replay regenerated exactly the released a+100 emission, no duplicates.
	assertOutputs(t, p, append(append([]Output{}, wantCommitted...), Output{Key: "a", Total: 110, Count: 2}))
	phaseB(p)
	assertSameOutputs(t, p, baseline)
}

func TestBarrierAlignmentSkewedCut(t *testing.T) {
	p := NewPipeline(NewFileBackend(t.TempDir()), 2)
	mustSend(t, p, 0, "a", 10)
	mustBarrier(t, p, 0, 7)     // barrier arrives on input 0 first
	mustSend(t, p, 0, "a", 100) // post-barrier on input 0: buffered
	mustSend(t, p, 1, "b", 5)   // pre-barrier on input 1: included in cut
	if got := p.Totals(); got["a"] != 10 || got["b"] != 5 {
		t.Fatalf("before alignment completes Totals=%v want a=10 b=5 (post-barrier excluded)", got)
	}
	mustBarrier(t, p, 1, 7) // snapshot cut: offsets [1 1], a=10, b=5
	if got := p.CommittedOffsets(); !reflect.DeepEqual(got, []int64{1, 1}) {
		t.Fatalf("CommittedOffsets=%v want [1 1]", got)
	}
	if got := p.Totals(); got["a"] != 110 {
		t.Fatalf("after release Totals=%v want a=110", got)
	}
	p.Crash()
	if err := p.Restore(); err != nil {
		t.Fatalf("Restore: %v", err)
	}
	// Snapshot content excludes the post-barrier record entirely.
	if got := p.Totals(); !reflect.DeepEqual(got, map[string]int64{"a": 10, "b": 5}) {
		t.Fatalf("restored Totals=%v want a=10 b=5", got)
	}
	assertOutputs(t, p, []Output{{Key: "a", Total: 10, Count: 1}, {Key: "b", Total: 5, Count: 1}})
	if err := p.ReplayFromSource(); err != nil {
		t.Fatalf("Replay: %v", err)
	}
	assertOutputs(t, p, []Output{
		{Key: "a", Total: 10, Count: 1},
		{Key: "b", Total: 5, Count: 1},
		{Key: "a", Total: 110, Count: 2},
	})
}

func TestFreshPipelineRestoreDeduplicatesResentRecords(t *testing.T) {
	dir := t.TempDir()
	p1 := NewPipeline(NewFileBackend(dir), 2)
	mustSend(t, p1, 0, "a", 10)
	mustSend(t, p1, 1, "b", 5)
	barrierAll(t, p1, 2, 1)

	// New instance over same backend: re-sending snapshotted records is a no-op.
	p2 := NewPipeline(NewFileBackend(dir), 2)
	if err := p2.Restore(); err != nil {
		t.Fatalf("Restore: %v", err)
	}
	mustSend(t, p2, 0, "a", 10) // offset 0 < committed 1: deduplicated
	mustSend(t, p2, 1, "b", 5)  // deduplicated
	mustSend(t, p2, 0, "a", 1)  // new
	assertOutputs(t, p2, []Output{
		{Key: "a", Total: 10, Count: 1},
		{Key: "b", Total: 5, Count: 1},
		{Key: "a", Total: 11, Count: 2},
	})
}

func TestCorruptSnapshotRejected(t *testing.T) {
	dir := t.TempDir()
	p := NewPipeline(NewFileBackend(dir), 1)
	mustSend(t, p, 0, "a", 42)
	mustBarrier(t, p, 0, 1)

	path := filepath.Join(dir, "snapshot.bin")
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read snapshot: %v", err)
	}
	// Flip a payload byte -> CRC mismatch.
	data[len(data)/2] ^= 0xFF
	if err := os.WriteFile(path, data, 0o644); err != nil {
		t.Fatal(err)
	}
	if _, _, err := NewFileBackend(dir).LoadSnapshot(); err == nil {
		t.Fatal("LoadSnapshot must reject CRC-corrupt snapshot")
	}
	p2 := NewPipeline(NewFileBackend(dir), 1)
	if err := p2.Restore(); err == nil {
		t.Fatal("Restore must reject corrupt snapshot")
	}
	// Truncated snapshot is also rejected.
	if err := os.WriteFile(path, data[:len(data)/2], 0o644); err != nil {
		t.Fatal(err)
	}
	if _, _, err := NewFileBackend(dir).LoadSnapshot(); err == nil {
		t.Fatal("LoadSnapshot must reject truncated snapshot")
	}
}

func TestPipelineValidationErrors(t *testing.T) {
	p := NewPipeline(nil, 2)
	if err := p.SendRecord(2, "a", 1); err == nil {
		t.Fatal("out-of-range input must error")
	}
	if err := p.SendRecord(0, "", 1); err == nil {
		t.Fatal("empty key must error")
	}
	mustBarrier(t, p, 0, 5)
	if err := p.InjectBarrier(1, 6); err == nil {
		t.Fatal("mismatched pending barrier id must error")
	}
	if err := p.InjectBarrier(0, 5); err == nil {
		t.Fatal("duplicate barrier on same input must error")
	}
	mustBarrier(t, p, 1, 5)
	if err := p.InjectBarrier(0, 5); err == nil {
		t.Fatal("stale (already completed) barrier must error")
	}
}

var cdcEvents = []ChangeEvent{
	{LSN: 1, Op: OpInsert, Key: "a", Value: 10},
	{LSN: 2, Op: OpInsert, Key: "b", Value: 20},
	{LSN: 3, Op: OpUpdate, Key: "a", Value: 15},
	{LSN: 4, Op: OpDelete, Key: "b"},
	{LSN: 5, Op: OpInsert, Key: "c", Value: 7},
	{LSN: 6, Op: OpDelete, Key: "missing"},
}

func TestCDCApplyInsertUpdateDeleteOrdering(t *testing.T) {
	path := filepath.Join(t.TempDir(), "wal.bin")
	if err := WriteWAL(path, cdcEvents); err != nil {
		t.Fatalf("WriteWAL: %v", err)
	}
	got, err := ReadWAL(path)
	if err != nil {
		t.Fatalf("ReadWAL: %v", err)
	}
	if !reflect.DeepEqual(got, cdcEvents) {
		t.Fatalf("WAL round-trip\n got %v\nwant %v", got, cdcEvents)
	}
	tail := NewTailer(nil)
	n, err := tail.CatchUp(path)
	if err != nil || n != 6 {
		t.Fatalf("CatchUp n=%d err=%v want 6,nil", n, err)
	}
	want := map[string]int64{"a": 15, "c": 7}
	if got := tail.View().Snapshot(); !reflect.DeepEqual(got, want) {
		t.Fatalf("view=%v want %v", got, want)
	}
	if _, ok := tail.View().Get("b"); ok {
		t.Fatal("deleted key b still present")
	}
	if tail.LastLSN() != 6 {
		t.Fatalf("LastLSN=%d want 6", tail.LastLSN())
	}
}

func TestCDCResumeFromCheckpointedLSNMidWAL(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "wal.bin")
	if err := WriteWAL(path, cdcEvents); err != nil {
		t.Fatal(err)
	}
	v := NewMaterializedView()
	for _, ev := range cdcEvents[:3] {
		if !v.Apply(ev) {
			t.Fatalf("Apply LSN %d rejected", ev.LSN)
		}
	}
	ckpt := filepath.Join(dir, "view.bin")
	if err := v.SaveCheckpoint(ckpt); err != nil {
		t.Fatalf("SaveCheckpoint: %v", err)
	}
	loaded, err := LoadCheckpoint(ckpt)
	if err != nil {
		t.Fatalf("LoadCheckpoint: %v", err)
	}
	if loaded.LastApplied() != 3 {
		t.Fatalf("loaded LastApplied=%d want 3", loaded.LastApplied())
	}
	tail := NewTailer(loaded)
	n, err := tail.CatchUp(path)
	if err != nil || n != 3 {
		t.Fatalf("resume CatchUp n=%d err=%v want 3,nil (LSNs 4..6 only)", n, err)
	}
	full := NewTailer(nil)
	if _, err := full.CatchUp(path); err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(tail.View().Snapshot(), full.View().Snapshot()) {
		t.Fatalf("resumed view %v != full view %v", tail.View().Snapshot(), full.View().Snapshot())
	}
}

func TestCDCDuplicateReplayIdempotent(t *testing.T) {
	path := filepath.Join(t.TempDir(), "wal.bin")
	if err := WriteWAL(path, cdcEvents); err != nil {
		t.Fatal(err)
	}
	tail := NewTailer(nil)
	if n, err := tail.CatchUp(path); err != nil || n != 6 {
		t.Fatalf("first CatchUp n=%d err=%v", n, err)
	}
	before := tail.View().Snapshot()
	if n, err := tail.CatchUp(path); err != nil || n != 0 {
		t.Fatalf("replay CatchUp n=%d err=%v want 0,nil", n, err)
	}
	if !reflect.DeepEqual(tail.View().Snapshot(), before) {
		t.Fatalf("view changed on replay: %v vs %v", tail.View().Snapshot(), before)
	}
	if tail.View().Apply(cdcEvents[2]) {
		t.Fatal("Apply of already-applied LSN must return false")
	}
}

func TestTornWALTailStopsCleanly(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "wal.bin")
	if err := WriteWAL(path, cdcEvents[:3]); err != nil {
		t.Fatal(err)
	}
	f, err := os.OpenFile(path, os.O_APPEND|os.O_WRONLY, 0o644)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := f.Write([]byte{0, 0, 0, 40, 1, 2, 3}); err != nil { // truncated frame
		t.Fatal(err)
	}
	if err := f.Close(); err != nil {
		t.Fatal(err)
	}
	events, err := ReadWAL(path)
	if err != nil {
		t.Fatalf("ReadWAL with torn tail must not error: %v", err)
	}
	if !reflect.DeepEqual(events, cdcEvents[:3]) {
		t.Fatalf("ReadWAL=%v want first 3 events", events)
	}
	tail := NewTailer(nil)
	if n, err := tail.CatchUp(path); err != nil || n != 3 {
		t.Fatalf("CatchUp n=%d err=%v want 3,nil", n, err)
	}
	if tail.LastLSN() != 3 {
		t.Fatalf("LastLSN=%d want 3", tail.LastLSN())
	}

	// Corrupt CRC in the last record: stop before it, keep earlier prefix.
	path2 := filepath.Join(dir, "wal2.bin")
	if err := WriteWAL(path2, cdcEvents[:3]); err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(path2)
	if err != nil {
		t.Fatal(err)
	}
	data[len(data)-1] ^= 0xFF
	if err := os.WriteFile(path2, data, 0o644); err != nil {
		t.Fatal(err)
	}
	events, err = ReadWAL(path2)
	if err != nil || len(events) != 2 {
		t.Fatalf("corrupt-tail ReadWAL len=%d err=%v want 2,nil", len(events), err)
	}
}

func TestViewCheckpointLSNAndCorruption(t *testing.T) {
	dir := t.TempDir()
	v := NewMaterializedView()
	v.Apply(ChangeEvent{LSN: 10, Op: OpInsert, Key: "x", Value: 1})
	v.Apply(ChangeEvent{LSN: 11, Op: OpUpdate, Key: "x", Value: 2})
	path := filepath.Join(dir, "view.bin")
	if err := v.SaveCheckpoint(path); err != nil {
		t.Fatal(err)
	}
	loaded, err := LoadCheckpoint(path)
	if err != nil {
		t.Fatal(err)
	}
	if loaded.LastApplied() != 11 {
		t.Fatalf("LastApplied=%d want 11", loaded.LastApplied())
	}
	if loaded.Apply(ChangeEvent{LSN: 11, Op: OpUpdate, Key: "x", Value: 99}) {
		t.Fatal("LSN <= checkpointed LSN must be skipped after restore")
	}
	if val, _ := loaded.Get("x"); val != 2 {
		t.Fatalf("x=%d want 2", val)
	}
	// Missing checkpoint -> empty view, no error. Corrupt -> error.
	missing, err := LoadCheckpoint(filepath.Join(dir, "nope.bin"))
	if err != nil || missing.LastApplied() != 0 || missing.Len() != 0 {
		t.Fatalf("missing checkpoint: view=%v err=%v", missing, err)
	}
	bad := filepath.Join(dir, "bad.bin")
	if err := os.WriteFile(bad, []byte("garbage-garbage"), 0o644); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadCheckpoint(bad); err == nil {
		t.Fatal("corrupt checkpoint must error")
	}
}

func TestCDCValidationErrors(t *testing.T) {
	dir := t.TempDir()
	if err := WriteWAL(filepath.Join(dir, "w.bin"), []ChangeEvent{{LSN: 1, Op: Op(99), Key: "a"}}); err == nil {
		t.Fatal("invalid op must error")
	}
	if _, err := ReadWAL(filepath.Join(dir, "missing.bin")); err == nil {
		t.Fatal("missing WAL must error on read")
	}
	if _, err := NewTailer(nil).CatchUp(filepath.Join(dir, "missing.bin")); err == nil {
		t.Fatal("CatchUp on missing WAL must error")
	}
}

// Regression: a rejected barrier must never enter the durable log, so
// Crash/Restore/Replay after the rejection recovers cleanly.
func TestRejectedBarrierDoesNotPoisonReplay(t *testing.T) {
	script := func(p *Pipeline) {
		mustSend(t, p, 0, "a", 10)
		mustSend(t, p, 1, "b", 5)
		mustBarrier(t, p, 0, 5)
		mustBarrier(t, p, 1, 5)
		mustSend(t, p, 0, "a", 1)
		barrierAll(t, p, 2, 6)
	}
	baseline := NewPipeline(NewFileBackend(t.TempDir()), 2)
	script(baseline)

	p := NewPipeline(NewFileBackend(t.TempDir()), 2)
	mustSend(t, p, 0, "a", 10)
	mustSend(t, p, 1, "b", 5)
	mustBarrier(t, p, 0, 5)
	if err := p.InjectBarrier(1, 6); err == nil {
		t.Fatal("mismatched barrier must be rejected")
	}
	if err := p.InjectBarrier(0, 5); err == nil {
		t.Fatal("duplicate barrier must be rejected")
	}
	p.Crash()
	if err := p.Restore(); err != nil {
		t.Fatalf("Restore after rejected barriers: %v", err)
	}
	if err := p.ReplayFromSource(); err != nil {
		t.Fatalf("Replay after rejected barriers must recover (log not poisoned): %v", err)
	}
	mustBarrier(t, p, 1, 5)
	mustSend(t, p, 0, "a", 1)
	barrierAll(t, p, 2, 6)
	assertSameOutputs(t, p, baseline)
}

// failLoadBackend simulates a corrupt/unreadable backend: every load fails.
type failLoadBackend struct{}

func (failLoadBackend) SaveSnapshot(s *Snapshot) error { return nil }
func (failLoadBackend) LoadSnapshot() (*Snapshot, bool, error) {
	return nil, false, errors.New("corrupt backend")
}

// offsetMismatchBackend returns a snapshot whose offsets don't fit the pipeline.
type offsetMismatchBackend struct{}

func (offsetMismatchBackend) SaveSnapshot(s *Snapshot) error { return nil }
func (offsetMismatchBackend) LoadSnapshot() (*Snapshot, bool, error) {
	return &Snapshot{BarrierID: 1, Offsets: []int64{0, 0, 0}}, true, nil
}

func TestFailedRestoreLeavesPipelineCrashed(t *testing.T) {
	for name, backend := range map[string]StateBackend{
		"load-error":      failLoadBackend{},
		"offset-mismatch": offsetMismatchBackend{},
	} {
		p := NewPipeline(backend, 2)
		if err := p.Restore(); err == nil {
			t.Fatalf("%s: Restore must error", name)
		}
		if err := p.SendRecord(0, "a", 1); !errors.Is(err, ErrCrashed) {
			t.Fatalf("%s: SendRecord after failed Restore err=%v want ErrCrashed", name, err)
		}
		if err := p.InjectBarrier(0, 1); !errors.Is(err, ErrCrashed) {
			t.Fatalf("%s: InjectBarrier after failed Restore err=%v want ErrCrashed", name, err)
		}
		if err := p.ReplayFromSource(); !errors.Is(err, ErrCrashed) {
			t.Fatalf("%s: Replay after failed Restore err=%v want ErrCrashed", name, err)
		}
	}
}

// flakyBackend fails its first failFirst saves, then behaves like memBackend.
type flakyBackend struct {
	snap      *Snapshot
	failFirst int
	calls     int
}

func cloneSnapForTest(s *Snapshot) *Snapshot {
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

func (f *flakyBackend) SaveSnapshot(s *Snapshot) error {
	f.calls++
	if f.calls <= f.failFirst {
		return errors.New("simulated save failure")
	}
	f.snap = cloneSnapForTest(s)
	return nil
}
func (f *flakyBackend) LoadSnapshot() (*Snapshot, bool, error) {
	if f.snap == nil {
		return nil, false, nil
	}
	return cloneSnapForTest(f.snap), true, nil
}

func TestSaveFailureCompletingBarrierRetry(t *testing.T) {
	// Live re-delivery of the completing barrier retries the failed save.
	p := NewPipeline(&flakyBackend{failFirst: 1}, 2)
	mustSend(t, p, 0, "a", 10)
	mustBarrier(t, p, 0, 1)
	mustSend(t, p, 0, "a", 100) // buffered post-barrier
	mustSend(t, p, 1, "b", 5)   // pre-barrier
	if err := p.InjectBarrier(1, 1); err == nil {
		t.Fatal("completing barrier must surface the save failure")
	}
	// Buffered records stay buffered; retrying completion succeeds.
	if err := p.InjectBarrier(1, 1); err != nil {
		t.Fatalf("re-delivered completing barrier must retry save: %v", err)
	}
	assertOutputs(t, p, []Output{
		{Key: "a", Total: 10, Count: 1},
		{Key: "b", Total: 5, Count: 1},
		{Key: "a", Total: 110, Count: 2},
	})
	if got := p.CommittedOffsets(); !reflect.DeepEqual(got, []int64{1, 1}) {
		t.Fatalf("CommittedOffsets=%v want [1 1]", got)
	}

	// Same failure, recovered via Crash/Restore/Replay instead of live retry.
	p2 := NewPipeline(&flakyBackend{failFirst: 1}, 2)
	mustSend(t, p2, 0, "a", 10)
	mustBarrier(t, p2, 0, 1)
	mustSend(t, p2, 0, "a", 100)
	mustSend(t, p2, 1, "b", 5)
	if err := p2.InjectBarrier(1, 1); err == nil {
		t.Fatal("completing barrier must surface the save failure")
	}
	p2.Crash()
	if err := p2.Restore(); err != nil {
		t.Fatalf("Restore: %v", err)
	}
	if err := p2.ReplayFromSource(); err != nil {
		t.Fatalf("Replay must retry the failed snapshot save: %v", err)
	}
	assertOutputs(t, p2, []Output{
		{Key: "a", Total: 10, Count: 1},
		{Key: "b", Total: 5, Count: 1},
		{Key: "a", Total: 110, Count: 2},
	})
}

func TestReplayTwiceIdempotent(t *testing.T) {
	p := NewPipeline(NewFileBackend(t.TempDir()), 2)
	mustSend(t, p, 0, "a", 10)
	mustBarrier(t, p, 0, 5)
	mustSend(t, p, 0, "a", 100) // buffered
	mustSend(t, p, 1, "b", 5)
	p.Crash()
	if err := p.Restore(); err != nil {
		t.Fatalf("Restore: %v", err)
	}
	if err := p.ReplayFromSource(); err != nil {
		t.Fatalf("first Replay: %v", err)
	}
	want := []Output{{Key: "a", Total: 10, Count: 1}, {Key: "b", Total: 5, Count: 1}}
	assertOutputs(t, p, want)
	if err := p.ReplayFromSource(); err != nil {
		t.Fatalf("second Replay must be a no-op, not an error: %v", err)
	}
	assertOutputs(t, p, want)
	mustBarrier(t, p, 1, 5) // pending alignment survived both replays
	assertOutputs(t, p, append(want, Output{Key: "a", Total: 110, Count: 2}))
}

func TestWriteWALRejectsBadLSNAndOversized(t *testing.T) {
	dir := t.TempDir()
	cases := map[string][]ChangeEvent{
		"lsn-zero":         {{LSN: 0, Op: OpInsert, Key: "a", Value: 1}},
		"lsn-zero-second":  {{LSN: 1, Op: OpInsert, Key: "a"}, {LSN: 0, Op: OpInsert, Key: "b"}},
		"lsn-equal":        {{LSN: 1, Op: OpInsert, Key: "a"}, {LSN: 1, Op: OpInsert, Key: "b"}},
		"lsn-decreasing":   {{LSN: 3, Op: OpInsert, Key: "a"}, {LSN: 2, Op: OpUpdate, Key: "a"}},
		"oversized-record": {{LSN: 1, Op: OpInsert, Key: strings.Repeat("k", 1<<20), Value: 1}}, // payload > 1MiB limit
	}
	for name, events := range cases {
		if err := WriteWAL(filepath.Join(dir, name+".bin"), events); err == nil {
			t.Fatalf("%s: WriteWAL must reject", name)
		}
	}
	// Apply still returns false for LSN <= lastApplied, including LSN 0.
	v := NewMaterializedView()
	if v.Apply(ChangeEvent{LSN: 0, Op: OpInsert, Key: "a"}) {
		t.Fatal("Apply must reject LSN 0")
	}
}

func TestAsymmetricSnapshotRejectedAndNegativeOffset(t *testing.T) {
	dir := t.TempDir()
	b := NewFileBackend(dir)
	if err := b.SaveSnapshot(&Snapshot{
		BarrierID: 1,
		Totals:    map[string]int64{"a": 1},
		Counts:    map[string]int64{},
		Offsets:   []int64{0},
	}); err == nil {
		t.Fatal("Totals without matching Counts must be rejected")
	}
	if err := b.SaveSnapshot(&Snapshot{
		BarrierID: 1,
		Totals:    map[string]int64{},
		Counts:    map[string]int64{"a": 1},
		Offsets:   []int64{0},
	}); err == nil {
		t.Fatal("Counts without matching Totals must be rejected")
	}
	if err := b.SaveSnapshot(&Snapshot{
		BarrierID: 1,
		Totals:    map[string]int64{"a": 1},
		Counts:    map[string]int64{"a": 1},
		Offsets:   []int64{0},
	}); err != nil {
		t.Fatalf("symmetric snapshot must save: %v", err)
	}
	// A stored snapshot with a negative offset is corrupt on decode.
	bad := &Snapshot{BarrierID: 2, Totals: map[string]int64{}, Counts: map[string]int64{}, Offsets: []int64{-1}}
	if err := b.SaveSnapshot(bad); err != nil {
		t.Fatalf("SaveSnapshot(negative offset): %v", err)
	}
	if _, _, err := b.LoadSnapshot(); err == nil {
		t.Fatal("decode must reject negative offsets")
	}
}

func BenchmarkPipelineSend(b *testing.B) {
	p := NewPipeline(nil, 2)
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_ = p.SendRecord(i%2, "k", 1)
	}
	_ = p.Outputs()
}

func BenchmarkTailerCatchUp(b *testing.B) {
	path := filepath.Join(b.TempDir(), "wal.bin")
	if err := WriteWAL(path, cdcEvents); err != nil {
		b.Fatal(err)
	}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		tail := NewTailer(nil)
		if _, err := tail.CatchUp(path); err != nil {
			b.Fatal(err)
		}
	}
}
