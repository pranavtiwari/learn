package mvcc

import (
	"bytes"
	"errors"
	"fmt"
	"strings"
	"sync"
	"testing"
)

func mustCommit(t *testing.T, txn *Txn) {
	t.Helper()
	if err := txn.Commit(); err != nil {
		t.Fatalf("commit: %v", err)
	}
}

func seed(t *testing.T, s *Store, kv map[string]string) {
	t.Helper()
	txn := s.Begin(Serializable)
	for k, v := range kv {
		txn.Put(k, []byte(v))
	}
	mustCommit(t, txn)
}

func TestBasicPutCommitGetLatest(t *testing.T) {
	s := NewStore()
	if s.Version() != 0 {
		t.Fatalf("empty store Version = %d, want 0", s.Version())
	}
	txn := s.Begin(SnapshotIsolation)
	txn.Put("a", []byte("1"))
	mustCommit(t, txn)
	if s.Version() != 1 {
		t.Fatalf("Version after one writing commit = %d, want 1", s.Version())
	}
	got, ok := s.GetLatest("a")
	if !ok || string(got) != "1" {
		t.Fatalf("GetLatest(a) = %q,%v want \"1\",true", got, ok)
	}
	if _, ok := s.GetLatest("missing"); ok {
		t.Fatal("missing key reported present")
	}
	// GetLatest returns a copy: mutating it must not corrupt the store.
	got[0] = 'X'
	again, _ := s.GetLatest("a")
	if string(again) != "1" {
		t.Fatalf("store corrupted via returned slice: %q", again)
	}
}

func TestPutCopiesInput(t *testing.T) {
	s := NewStore()
	buf := []byte("v1")
	txn := s.Begin(SnapshotIsolation)
	txn.Put("a", buf)
	buf[0] = 'X'
	mustCommit(t, txn)
	got, _ := s.GetLatest("a")
	if string(got) != "v1" {
		t.Fatalf("Put aliased caller slice: got %q", got)
	}
}

func TestSnapshotVisibilityRepeatableRead(t *testing.T) {
	s := NewStore()
	seed(t, s, map[string]string{"a": "old"})

	reader := s.Begin(SnapshotIsolation)
	writer := s.Begin(SnapshotIsolation)
	writer.Put("a", []byte("new"))
	mustCommit(t, writer)

	// Reader began before writer committed: still sees the old value, twice.
	for i := 0; i < 2; i++ {
		got, ok := reader.Get("a")
		if !ok || string(got) != "old" {
			t.Fatalf("snapshot read %d = %q,%v want \"old\",true", i, got, ok)
		}
	}
	// A transaction begun after the commit sees the new value.
	fresh := s.Begin(SnapshotIsolation)
	got, _ := fresh.Get("a")
	if string(got) != "new" {
		t.Fatalf("fresh snapshot read %q, want \"new\"", got)
	}
	// Reader's commit (no writes) must not advance the version counter.
	before := s.Version()
	mustCommit(t, reader)
	if s.Version() != before {
		t.Fatalf("empty commit advanced Version %d -> %d", before, s.Version())
	}
}

func TestReadYourWritesAndOwnDelete(t *testing.T) {
	s := NewStore()
	seed(t, s, map[string]string{"a": "committed"})
	txn := s.Begin(SnapshotIsolation)
	txn.Put("a", []byte("mine"))
	if got, ok := txn.Get("a"); !ok || string(got) != "mine" {
		t.Fatalf("read-your-writes = %q,%v", got, ok)
	}
	txn.Delete("a")
	if _, ok := txn.Get("a"); ok {
		t.Fatal("own delete still visible via Get")
	}
	txn.Put("b", []byte("bee"))
	if got, ok := txn.Get("b"); !ok || string(got) != "bee" {
		t.Fatalf("own new key = %q,%v", got, ok)
	}
	mustCommit(t, txn)
	if _, ok := s.GetLatest("a"); ok {
		t.Fatal("committed delete of a not visible in GetLatest")
	}
	if got, _ := s.GetLatest("b"); string(got) != "bee" {
		t.Fatalf("b = %q, want bee", got)
	}
}

func TestWriteWriteConflictFirstCommitterWins(t *testing.T) {
	s := NewStore()
	seed(t, s, map[string]string{"a": "0"})

	t1 := s.Begin(SnapshotIsolation)
	t2 := s.Begin(SnapshotIsolation)
	t1.Put("a", []byte("t1"))
	t2.Put("a", []byte("t2"))
	mustCommit(t, t1)
	if err := t2.Commit(); !errors.Is(err, ErrConflict) {
		t.Fatalf("second committer err = %v, want ErrConflict", err)
	}
	// Lost update prevented: first value retained, loser's other writes atomically absent.
	if got, _ := s.GetLatest("a"); string(got) != "t1" {
		t.Fatalf("a = %q, want t1", got)
	}
}

func TestBlindWriteAfterSnapshotConflict(t *testing.T) {
	s := NewStore()
	seed(t, s, map[string]string{"a": "0"})

	blind := s.Begin(SnapshotIsolation)
	other := s.Begin(SnapshotIsolation)
	other.Put("a", []byte("other"))
	mustCommit(t, other)
	// Blind never read a, but its write still conflicts with other's commit.
	blind.Put("a", []byte("blind"))
	blind.Put("side", []byte("effect"))
	if err := blind.Commit(); !errors.Is(err, ErrConflict) {
		t.Fatalf("blind write err = %v, want ErrConflict", err)
	}
	if _, ok := s.GetLatest("side"); ok {
		t.Fatal("conflicting commit partially applied (side effect leaked)")
	}
}

func TestDeleteVsWriteConflict(t *testing.T) {
	s := NewStore()
	seed(t, s, map[string]string{"a": "0"})

	deleter := s.Begin(SnapshotIsolation)
	writer := s.Begin(SnapshotIsolation)
	deleter.Delete("a")
	writer.Put("a", []byte("w"))
	mustCommit(t, deleter)
	if err := writer.Commit(); !errors.Is(err, ErrConflict) {
		t.Fatalf("write vs committed delete err = %v, want ErrConflict", err)
	}
	if _, ok := s.GetLatest("a"); ok {
		t.Fatal("a should be deleted")
	}
}

func TestReadOnlyTxn(t *testing.T) {
	s := NewStore()
	seed(t, s, map[string]string{"a": "v"})

	ro := s.BeginReadOnly()
	if got, ok := ro.Get("a"); !ok || string(got) != "v" {
		t.Fatalf("read-only snapshot read = %q,%v", got, ok)
	}
	before := s.Version()
	mustCommit(t, ro)
	if s.Version() != before {
		t.Fatalf("read-only commit advanced Version %d -> %d", before, s.Version())
	}

	violator := s.BeginReadOnly()
	violator.Put("a", []byte("nope"))
	if err := violator.Commit(); !errors.Is(err, ErrReadOnly) {
		t.Fatalf("read-only Put commit err = %v, want ErrReadOnly", err)
	}
	if got, _ := s.GetLatest("a"); string(got) != "v" {
		t.Fatalf("read-only write leaked: a = %q", got)
	}

	deleter := s.BeginReadOnly()
	deleter.Delete("a")
	if err := deleter.Commit(); !errors.Is(err, ErrReadOnly) {
		t.Fatalf("read-only Delete commit err = %v, want ErrReadOnly", err)
	}
}

func TestUseAfterCommitAndAbort(t *testing.T) {
	s := NewStore()
	txn := s.Begin(SnapshotIsolation)
	txn.Put("a", []byte("1"))
	mustCommit(t, txn)
	if err := txn.Commit(); !errors.Is(err, ErrTxnDone) {
		t.Fatalf("second Commit err = %v, want ErrTxnDone", err)
	}

	aborted := s.Begin(SnapshotIsolation)
	aborted.Put("a", []byte("2"))
	aborted.Rollback()
	if err := aborted.Commit(); !errors.Is(err, ErrTxnDone) {
		t.Fatalf("Commit after Rollback err = %v, want ErrTxnDone", err)
	}
	if got, _ := s.GetLatest("a"); string(got) != "1" {
		t.Fatalf("aborted write leaked: a = %q", got)
	}

	aborted2 := s.Begin(SnapshotIsolation)
	aborted2.Put("b", []byte("x"))
	aborted2.Abort()
	if _, ok := s.GetLatest("b"); ok {
		t.Fatal("Abort() alias did not discard writes")
	}
}

func TestAbortDiscards(t *testing.T) {
	s := NewStore()
	seed(t, s, map[string]string{"a": "keep"})
	txn := s.Begin(SnapshotIsolation)
	txn.Put("a", []byte("drop"))
	txn.Put("new", []byte("drop"))
	txn.Rollback()
	if got, _ := s.GetLatest("a"); string(got) != "keep" {
		t.Fatalf("a = %q, want keep", got)
	}
	if _, ok := s.GetLatest("new"); ok {
		t.Fatal("aborted insert became visible")
	}
	if s.Version() != 1 {
		t.Fatalf("abort advanced Version to %d, want 1", s.Version())
	}
}

func TestScanMergesSnapshotAndOwnWrites(t *testing.T) {
	s := NewStore()
	seed(t, s, map[string]string{
		"user:1": "ann", "user:2": "bob", "user:3": "cat", "other:1": "x",
	})
	txn := s.Begin(SnapshotIsolation)
	txn.Put("user:2", []byte("bobby"))
	txn.Delete("user:3")
	txn.Put("user:4", []byte("dan"))
	txn.Put("other:2", []byte("y"))

	pairs := txn.Scan("user:")
	want := []KeyValue{
		{Key: "user:1", Value: []byte("ann")},
		{Key: "user:2", Value: []byte("bobby")},
		{Key: "user:4", Value: []byte("dan")},
	}
	if len(pairs) != len(want) {
		t.Fatalf("Scan returned %v, want %v", pairs, want)
	}
	for i := range want {
		if pairs[i].Key != want[i].Key || !bytes.Equal(pairs[i].Value, want[i].Value) {
			t.Fatalf("pair %d = %v, want %v", i, pairs[i], want[i])
		}
	}
	// Empty prefix scans everything visible.
	if all := txn.Scan(""); len(all) != 5 { // user:1,user:2,user:4,other:1,other:2
		t.Fatalf("Scan(\"\") = %v, want 5 pairs", all)
	}
	if none := txn.Scan("nope:"); len(none) != 0 {
		t.Fatalf("Scan(nope:) = %v, want empty", none)
	}
	txn.Rollback()
}

func TestScanSnapshotIsolationFromLaterCommits(t *testing.T) {
	s := NewStore()
	seed(t, s, map[string]string{"k:1": "old"})
	reader := s.Begin(SnapshotIsolation)
	writer := s.Begin(SnapshotIsolation)
	writer.Put("k:1", []byte("new"))
	writer.Put("k:2", []byte("new2"))
	mustCommit(t, writer)

	pairs := reader.Scan("k:")
	if len(pairs) != 1 || pairs[0].Key != "k:1" || string(pairs[0].Value) != "old" {
		t.Fatalf("snapshot Scan = %v, want only k:1=old", pairs)
	}
	reader.Rollback()
}

func writeSkewScenario(t *testing.T, level IsolationLevel) (*Store, error) {
	t.Helper()
	s := NewStore()
	seed(t, s, map[string]string{"a": "100", "b": "100"})

	t1 := s.Begin(level)
	t2 := s.Begin(level)
	for _, txn := range []*Txn{t1, t2} {
		a, _ := txn.Get("a")
		b, _ := txn.Get("b")
		if string(a) != "100" || string(b) != "100" {
			t.Fatalf("invariant precondition broken: a=%q b=%q", a, b)
		}
	}
	t1.Put("a", []byte("0"))
	t2.Put("b", []byte("0"))
	if err := t1.Commit(); err != nil {
		t.Fatalf("first write-skew txn should commit: %v", err)
	}
	return s, t2.Commit()
}

func TestSSIWriteSkewDetected(t *testing.T) {
	s, err := writeSkewScenario(t, Serializable)
	if !errors.Is(err, ErrSerializationFailure) {
		t.Fatalf("second Serializable txn err = %v, want ErrSerializationFailure", err)
	}
	a, _ := s.GetLatest("a")
	b, _ := s.GetLatest("b")
	if string(a) != "0" || string(b) != "100" {
		t.Fatalf("final a=%q b=%q, want a=0 b=100 (invariant a+b>=100 preserved)", a, b)
	}
}

func TestSnapshotIsolationAllowsWriteSkew(t *testing.T) {
	s, err := writeSkewScenario(t, SnapshotIsolation)
	if err != nil {
		t.Fatalf("SI write-skew should commit (anomaly allowed): %v", err)
	}
	a, _ := s.GetLatest("a")
	b, _ := s.GetLatest("b")
	if string(a) != "0" || string(b) != "0" {
		t.Fatalf("SI final a=%q b=%q, want both 0 (the anomaly)", a, b)
	}
}

func TestSSIDisjointTxnsBothCommit(t *testing.T) {
	s := NewStore()
	seed(t, s, map[string]string{"a": "1", "b": "1"})

	t1 := s.Begin(Serializable)
	t2 := s.Begin(Serializable)
	if _, ok := t1.Get("a"); !ok {
		t.Fatal("t1 cannot read a")
	}
	if _, ok := t2.Get("b"); !ok {
		t.Fatal("t2 cannot read b")
	}
	t1.Put("a", []byte("10"))
	t2.Put("b", []byte("20"))
	mustCommit(t, t1)
	mustCommit(t, t2)
	if got, _ := s.GetLatest("a"); string(got) != "10" {
		t.Fatalf("a = %q, want 10", got)
	}
	if got, _ := s.GetLatest("b"); string(got) != "20" {
		t.Fatalf("b = %q, want 20", got)
	}
}

func TestSSISingleReaderWriterNoFalsePositive(t *testing.T) {
	// T1 reads a; disjoint T2 writes b and commits first; T1 writes a.
	// Edges: T1->T2 (T1 read... no) — T2 wrote b, T1 didn't read b, so no
	// outgoing edge; nobody committed-read "a", so no inbound edge. Commit OK.
	s := NewStore()
	seed(t, s, map[string]string{"a": "1", "b": "1"})

	t1 := s.Begin(Serializable)
	t2 := s.Begin(Serializable)
	_, _ = t1.Get("a")
	t2.Put("b", []byte("2"))
	mustCommit(t, t2)
	t1.Put("a", []byte("9"))
	mustCommit(t, t1)
	if got, _ := s.GetLatest("a"); string(got) != "9" {
		t.Fatalf("a = %q, want 9", got)
	}
}

func TestGarbageCollectionKeepsWatermarkVersion(t *testing.T) {
	s := NewStore()
	commitVal := func(v string) uint64 {
		txn := s.Begin(SnapshotIsolation)
		txn.Put("k", []byte(v))
		mustCommit(t, txn)
		return s.Version()
	}
	commitVal("v1")                    // TS1
	snap := s.Begin(SnapshotIsolation) // snapshot pinned at TS1
	commitVal("v2")                    // TS2
	commitVal("v3")                    // TS3
	commitVal("v4")                    // TS4
	if n := s.VersionCount("k"); n != 4 {
		t.Fatalf("VersionCount before GC = %d, want 4", n)
	}

	s.CollectGarbage(1)
	// Newest version <= 1 (v1) kept; chains above 1 untouched.
	if n := s.VersionCount("k"); n != 4 {
		t.Fatalf("VersionCount after GC(1) = %d, want 4 (v1 is newest <=1)", n)
	}
	// Transaction pinned at the watermark snapshot still reads correctly.
	if got, ok := snap.Get("k"); !ok || string(got) != "v1" {
		t.Fatalf("watermark snapshot read = %q,%v want v1,true", got, ok)
	}
	snap.Rollback()

	s.CollectGarbage(3)
	if n := s.VersionCount("k"); n != 2 {
		t.Fatalf("VersionCount after GC(3) = %d, want 2 (v3,v4)", n)
	}
	// A fresh snapshot at >=3 sees the newest committed value.
	fresh := s.Begin(SnapshotIsolation)
	if got, _ := fresh.Get("k"); string(got) != "v4" {
		t.Fatalf("fresh read = %q, want v4", got)
	}
	fresh.Rollback()
	if got, _ := s.GetLatest("k"); string(got) != "v4" {
		t.Fatalf("GetLatest after GC = %q, want v4", got)
	}
}

func TestGarbageCollectionTombstone(t *testing.T) {
	s := NewStore()
	seed(t, s, map[string]string{"k": "v1"}) // TS1
	txn := s.Begin(SnapshotIsolation)
	txn.Delete("k")
	mustCommit(t, txn) // TS2 tombstone
	at2 := s.Begin(SnapshotIsolation)
	txn2 := s.Begin(SnapshotIsolation)
	txn2.Put("k", []byte("v3"))
	mustCommit(t, txn2) // TS3

	s.CollectGarbage(2) // keep tombstone@2 (newest <=2) + v3@3
	if n := s.VersionCount("k"); n != 2 {
		t.Fatalf("VersionCount = %d, want 2", n)
	}
	// A snapshot at the tombstone still observes absence.
	if _, ok := at2.Get("k"); ok {
		t.Fatal("snapshot at TS=2 observed key after tombstone")
	}
	at2.Rollback()
	if got, _ := s.GetLatest("k"); string(got) != "v3" {
		t.Fatalf("GetLatest = %q, want v3", got)
	}
}

func TestSSIReadOnlyAnomalyDetected(t *testing.T) {
	// Fekete Read-Only Anomaly under Snapshot Isolation:
	// T3 begins before T1 commits; T2 begins after T1 commits and reads both x and y;
	// T1 ->wr T2 ->rw T3 ->rw T1 forms a non-serializable cycle even though T2 is read-only!
	s := NewStore()
	seed(t, s, map[string]string{"x": "0", "y": "0"})

	t3 := s.Begin(Serializable)
	_, _ = t3.Get("x") // sees x=0

	t1 := s.Begin(Serializable)
	_, _ = t1.Get("x")
	t1.Put("x", []byte("1"))
	mustCommit(t, t1)

	t2 := s.Begin(Serializable)
	vx, _ := t2.Get("x") // sees x=1 (T1 ->wr T2)
	vy, _ := t2.Get("y") // sees y=0
	if string(vx) != "1" || string(vy) != "0" {
		t.Fatalf("unexpected T2 snapshot: x=%q y=%q", vx, vy)
	}
	mustCommit(t, t2) // read-only commit

	t3.Put("y", []byte("1"))
	if err := t3.Commit(); !errors.Is(err, ErrSerializationFailure) {
		t.Fatalf("T3 commit err = %v, want ErrSerializationFailure (read-only anomaly)", err)
	}
}

func TestSSIScanPhantomWriteSkewDetected(t *testing.T) {
	// Neither "doc:a" nor "doc:b" exists initially, so Scan("doc:") finds 0 keys.
	// Predicate tracking must still catch phantom write skew when T1 inserts "doc:a" and T2 inserts "doc:b".
	s := NewStore()
	t1 := s.Begin(Serializable)
	t2 := s.Begin(Serializable)

	if len(t1.Scan("doc:")) != 0 || len(t2.Scan("doc:")) != 0 {
		t.Fatal("expected empty prefix scans")
	}
	t1.Put("doc:a", []byte("1"))
	t2.Put("doc:b", []byte("1"))
	mustCommit(t, t1)
	if err := t2.Commit(); !errors.Is(err, ErrSerializationFailure) {
		t.Fatalf("phantom scan write skew err = %v, want ErrSerializationFailure", err)
	}
}

func TestBeginReadOnlySerializable(t *testing.T) {
	s := NewStore()
	seed(t, s, map[string]string{"x": "0", "y": "0"})

	t3 := s.Begin(Serializable)
	_, _ = t3.Get("x")

	t1 := s.Begin(Serializable)
	t1.Put("x", []byte("1"))
	mustCommit(t, t1)

	t2 := s.BeginReadOnlyWithLevel(Serializable)
	_, _ = t2.Get("x")
	_, _ = t2.Get("y")
	mustCommit(t, t2)

	t3.Put("y", []byte("1"))
	if err := t3.Commit(); !errors.Is(err, ErrSerializationFailure) {
		t.Fatalf("T3 commit err = %v, want ErrSerializationFailure", err)
	}

	// CollectGarbage at watermark=2 preserves active checks for newer snapshots.
	s.CollectGarbage(2)
	t4 := s.Begin(Serializable)
	t5 := s.Begin(Serializable)
	_, _ = t4.Get("x")
	_, _ = t4.Get("y")
	_, _ = t5.Get("x")
	_, _ = t5.Get("y")
	t4.Put("x", []byte("2"))
	t5.Put("y", []byte("2"))
	mustCommit(t, t4)
	if err := t5.Commit(); !errors.Is(err, ErrSerializationFailure) {
		t.Fatalf("post-GC write skew err = %v, want ErrSerializationFailure", err)
	}
}

func TestIsolationLevelString(t *testing.T) {
	if got := SnapshotIsolation.String(); got != "SnapshotIsolation" {
		t.Fatalf("SnapshotIsolation.String() = %q", got)
	}
	if got := Serializable.String(); got != "Serializable" {
		t.Fatalf("Serializable.String() = %q", got)
	}
	if !strings.Contains(IsolationLevel(99).String(), "Unknown") {
		t.Fatalf("unknown level String() = %q", IsolationLevel(99).String())
	}
}

func TestSSIBlindWriteAndReadWriteCycleDetected(t *testing.T) {
	s := NewStore()
	seed(t, s, map[string]string{"a": "0", "b": "0", "c": "0"}) // Version 1

	t0 := s.Begin(Serializable) // snapshot 1
	if v, ok := t0.Get("a"); !ok || string(v) != "0" {
		t.Fatalf("t0.Get(a) = %q,%v", v, ok)
	}
	t1 := s.Begin(Serializable) // snapshot 1
	t1.Put("a", []byte("1"))
	mustCommit(t, t1) // TS=2; adds rw edge t0 -> t1

	t2 := s.Begin(Serializable) // snapshot 2 (sees t1, missed t0's upcoming write to c)
	if v, ok := t2.Get("c"); !ok || string(v) != "0" {
		t.Fatalf("t2.Get(c) = %q,%v", v, ok)
	}

	// t0 writes c and commits at TS=3; records rw edge t2 -> t0.
	t0.Put("c", []byte("1"))
	mustCommit(t, t0)

	// t2 blind-writes a (ww edge t1 -> t2), closing cycle t2 -> t0 -> t1 -> t2.
	t2.Put("a", []byte("2"))
	if err := t2.Commit(); !errors.Is(err, ErrSerializationFailure) {
		t.Fatalf("expected ErrSerializationFailure on ww+rw cycle, got %v", err)
	}
}

func TestConcurrentDisjointCommits(t *testing.T) {
	s := NewStore()
	const writers = 10
	var wg sync.WaitGroup
	errs := make(chan error, writers)
	for i := 0; i < writers; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			key := fmt.Sprintf("k%d", i)
			txn := s.Begin(SnapshotIsolation)
			txn.Put(key, []byte(fmt.Sprintf("v%d", i)))
			if err := txn.Commit(); err != nil {
				errs <- err
			}
		}(i)
	}
	wg.Wait()
	close(errs)
	for err := range errs {
		t.Fatalf("concurrent disjoint commit failed: %v", err)
	}
	for i := 0; i < writers; i++ {
		got, ok := s.GetLatest(fmt.Sprintf("k%d", i))
		if !ok || string(got) != fmt.Sprintf("v%d", i) {
			t.Fatalf("k%d = %q,%v", i, got, ok)
		}
	}
	if s.Version() != writers {
		t.Fatalf("Version = %d, want %d", s.Version(), writers)
	}
}

func BenchmarkCommit(b *testing.B) {
	s := NewStore()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		txn := s.Begin(SnapshotIsolation)
		txn.Put("k", []byte("v"))
		if err := txn.Commit(); err != nil {
			b.Fatal(err)
		}
	}
}

func BenchmarkGetSnapshot(b *testing.B) {
	s := NewStore()
	txn := s.Begin(SnapshotIsolation)
	txn.Put("k", []byte("v"))
	if err := txn.Commit(); err != nil {
		b.Fatal(err)
	}
	reader := s.Begin(SnapshotIsolation)
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		if _, ok := reader.Get("k"); !ok {
			b.Fatal("key missing")
		}
	}
}
