package lincheck

import (
	"fmt"
	"math/rand"
	"sort"
	"sync"
	"testing"
)

func wr(id, val, start, end int) Op {
	return Op{ID: id, Kind: OpWrite, Key: "x", Value: val, Start: start, End: end}
}
func rd(id, val, start, end int) Op {
	return Op{ID: id, Kind: OpRead, Key: "x", Value: val, Start: start, End: end}
}
func wrK(id int, key string, val, start, end int) Op {
	return Op{ID: id, Kind: OpWrite, Key: key, Value: val, Start: start, End: end}
}
func rdK(id int, key string, val, start, end int) Op {
	return Op{ID: id, Kind: OpRead, Key: key, Value: val, Start: start, End: end}
}

func assertLinearizable(t *testing.T, ops []Op) {
	t.Helper()
	ok, witness := CheckLinearizable(ops)
	if !ok {
		t.Fatalf("expected linearizable, got false for %v", ops)
	}
	if len(witness) != len(ops) {
		t.Fatalf("witness length %d != ops length %d", len(witness), len(ops))
	}
	if !LinearizationValid(ops, witness) {
		t.Fatalf("checker witness failed independent validation: %v", witness)
	}
	if !IsLinearizable(ops) {
		t.Fatalf("IsLinearizable inconsistent with CheckLinearizable for %v", ops)
	}
}

func assertNotLinearizable(t *testing.T, ops []Op) {
	t.Helper()
	ok, witness := CheckLinearizable(ops)
	if ok {
		t.Fatalf("expected non-linearizable, got true (witness %v) for %v", witness, ops)
	}
	if witness != nil {
		t.Fatalf("expected nil witness on failure, got %v", witness)
	}
	if IsLinearizable(ops) {
		t.Fatalf("IsLinearizable inconsistent for %v", ops)
	}
}

func TestOpKindString(t *testing.T) {
	if OpRead.String() != "read" || OpWrite.String() != "write" {
		t.Fatalf("unexpected String(): %q %q", OpRead.String(), OpWrite.String())
	}
	if OpKind(99).String() != "unknown" {
		t.Fatalf("expected unknown, got %q", OpKind(99).String())
	}
}

func TestEmptyHistory(t *testing.T) {
	if err := ValidateHistory(nil); err != nil {
		t.Fatalf("empty history should validate: %v", err)
	}
	ok, witness := CheckLinearizable(nil)
	if !ok || len(witness) != 0 {
		t.Fatalf("empty: got (%v, %v), want (true, [])", ok, witness)
	}
	if witness == nil {
		t.Fatalf("empty witness should be non-nil empty slice")
	}
	assertLinearizable(t, []Op{})
}

func TestValidateHistory(t *testing.T) {
	valid := []Op{wr(0, 1, 1, 2), rd(1, 1, 3, 4)}
	if err := ValidateHistory(valid); err != nil {
		t.Fatalf("valid history rejected: %v", err)
	}
	cases := map[string][]Op{
		"duplicate IDs": {wr(0, 1, 1, 2), rd(0, 1, 3, 4)},
		"Start==End":    {wr(0, 1, 2, 2)},
		"Start>End":     {wr(0, 1, 3, 2)},
		"invalid kind":  {{ID: 0, Kind: OpKind(7), Key: "x", Start: 1, End: 2}},
		"negative kind": {{ID: 0, Kind: OpKind(-1), Key: "x", Start: 1, End: 2}},
	}
	for name, ops := range cases {
		if err := ValidateHistory(ops); err == nil {
			t.Fatalf("%s: expected validation error", name)
		}
		assertNotLinearizable(t, ops)
	}
}

func TestSingleWriteReadSequential(t *testing.T) {
	ops := []Op{wr(0, 1, 1, 2), rd(1, 1, 3, 4)}
	assertLinearizable(t, ops)
	// Read of initial value before any write.
	assertLinearizable(t, []Op{rd(0, 0, 1, 2), wr(1, 5, 3, 4), rd(2, 5, 5, 6)})
}

func TestStaleReadInvalid(t *testing.T) {
	// Write completes at t=2; a later read returns the old 0: not linearizable.
	ops := []Op{wr(0, 1, 1, 2), rd(1, 0, 3, 4)}
	assertNotLinearizable(t, ops)
}

func TestConcurrentWriteRead(t *testing.T) {
	// W overlaps R, so R may linearize before the write (sees 0)...
	assertLinearizable(t, []Op{wr(0, 1, 1, 4), rd(1, 0, 2, 3)})
	// ...or after it (sees 1).
	assertLinearizable(t, []Op{wr(0, 1, 1, 4), rd(1, 1, 2, 3)})
	// But never a value nobody wrote.
	assertNotLinearizable(t, []Op{wr(0, 1, 1, 4), rd(1, 2, 2, 3)})
}

func TestReadNeverWritten(t *testing.T) {
	assertNotLinearizable(t, []Op{rd(0, 2, 1, 2)})
	assertNotLinearizable(t, []Op{wr(0, 1, 1, 2), rd(1, 2, 3, 4)})
}

func TestTwoConcurrentWritesThenRead(t *testing.T) {
	base := func(readVal int) []Op {
		return []Op{wr(0, 1, 1, 5), wr(1, 2, 2, 6), rd(2, readVal, 7, 8)}
	}
	assertLinearizable(t, base(1)) // W2 linearized first, then W1
	assertLinearizable(t, base(2)) // W1, then W2
	assertNotLinearizable(t, base(3))
	assertNotLinearizable(t, base(0))
}

func TestPrecedenceEnforced(t *testing.T) {
	// W1 completes before W2 starts, and both complete before the read:
	// the read must observe 2.
	ops := []Op{wr(0, 1, 1, 2), wr(1, 2, 3, 4), rd(2, 1, 5, 6)}
	assertNotLinearizable(t, ops)
	okOps := []Op{wr(0, 1, 1, 2), wr(1, 2, 3, 4), rd(2, 2, 5, 6)}
	assertLinearizable(t, okOps)
}

func TestMultiKey(t *testing.T) {
	// Independent keys interleaved, overlapping across keys: valid.
	valid := []Op{
		wrK(0, "x", 1, 1, 6),
		wrK(1, "y", 9, 2, 7),
		rdK(2, "x", 1, 3, 4),
		rdK(3, "y", 9, 5, 8),
		rdK(4, "x", 1, 9, 10),
		rdK(5, "y", 9, 9, 11),
	}
	assertLinearizable(t, valid)

	// Cross-key stale: write to y completed, later read of y returns old 0.
	stale := []Op{
		wrK(0, "x", 1, 1, 2),
		wrK(1, "y", 9, 1, 2),
		rdK(2, "x", 1, 3, 4),
		rdK(3, "y", 0, 3, 4),
	}
	assertNotLinearizable(t, stale)
}

func TestLinearizationValidIndependent(t *testing.T) {
	ops := []Op{wr(0, 1, 1, 2), wr(1, 2, 3, 4), rd(2, 2, 5, 6)}
	if !LinearizationValid(ops, ops) {
		t.Fatalf("identity order should be a valid witness")
	}
	// Violates precedence (read first) and the sequential spec.
	if LinearizationValid(ops, []Op{ops[2], ops[0], ops[1]}) {
		t.Fatalf("read-first order must be invalid")
	}
	// Respects precedence among writes? No: W2 before W1 violates W1<W2 precedence.
	if LinearizationValid(ops, []Op{ops[1], ops[0], ops[2]}) {
		t.Fatalf("precedence-violating order must be invalid")
	}
	// Not a permutation.
	if LinearizationValid(ops, []Op{ops[0], ops[1]}) {
		t.Fatalf("short order must be invalid")
	}
	if LinearizationValid(ops, []Op{ops[0], ops[0], ops[2]}) {
		t.Fatalf("duplicate op must be invalid")
	}
	// Tampered op (different observed value) is not the same op.
	tampered := rd(2, 1, 5, 6)
	if LinearizationValid(ops, []Op{ops[0], ops[1], tampered}) {
		t.Fatalf("tampered witness op must be invalid")
	}
	// Overlapping ops may be reordered: witness checker must accept either.
	conc := []Op{wr(0, 1, 1, 4), rd(1, 0, 2, 3)}
	if !LinearizationValid(conc, []Op{conc[1], conc[0]}) {
		t.Fatalf("read-before-write is a valid witness for concurrent history")
	}
	if LinearizationValid(conc, []Op{conc[0], conc[1]}) {
		t.Fatalf("write-before-read would make read observe 1, not 0")
	}
	if !LinearizationValid(nil, nil) {
		t.Fatalf("empty order should validate empty history")
	}
	if LinearizationValid(ops, nil) {
		t.Fatalf("nil witness for non-empty history must be invalid")
	}
}

func TestRecorderSequential(t *testing.T) {
	reg := NewRegister(0)
	rec := NewRecorder()
	rec.Write(reg, 7)
	if got := rec.Read(reg); got != 7 {
		t.Fatalf("read after write = %d, want 7", got)
	}
	rec.Write(reg, 8)
	if got := rec.Read(reg); got != 8 {
		t.Fatalf("second read = %d, want 8", got)
	}
	hist := rec.History()
	if len(hist) != 4 {
		t.Fatalf("history length %d, want 4: %v", len(hist), hist)
	}
	for i, op := range hist {
		if op.ID != i {
			t.Fatalf("op %d has ID %d, want sequential from 0", i, op.ID)
		}
		if op.Start >= op.End {
			t.Fatalf("op %d Start>=End: %+v", i, op)
		}
	}
	if err := ValidateHistory(hist); err != nil {
		t.Fatalf("recorded history invalid: %v", err)
	}
	assertLinearizable(t, hist)
	// History returns a copy: mutating it must not affect the recorder.
	hist[0].Value = 999
	if rec.History()[0].Value == 999 {
		t.Fatalf("History() must return a copy")
	}
	if reg.Read() != 8 {
		t.Fatalf("register value = %d, want 8", reg.Read())
	}
}

func TestStaleRegisterHistoryRejected(t *testing.T) {
	sr := NewStaleRegister(0)
	if sr.Read() != 0 {
		t.Fatalf("initial stale read = %d, want 0", sr.Read())
	}
	sr.Write(1)
	if sr.Read() != 1 {
		t.Fatalf("fresh read after write = %d, want 1", sr.Read())
	}
	sr.SetStale(true)
	staleVal := sr.Read()
	if staleVal != 0 {
		t.Fatalf("stale read = %d, want frozen 0", staleVal)
	}
	sr.SetStale(false)
	if sr.Read() != 1 {
		t.Fatalf("read after clearing stale = %d, want 1", sr.Read())
	}
	// Fabricate the Jepsen nemesis history: write completes, then a
	// stale read serves the pre-write value. Checker must reject.
	ops := []Op{
		{ID: 0, Kind: OpWrite, Key: "x", Value: 1, Start: 1, End: 2},
		{ID: 1, Kind: OpRead, Key: "x", Value: staleVal, Start: 3, End: 4},
	}
	assertNotLinearizable(t, ops)
	// The same shape with a fresh read is fine.
	fresh := []Op{
		{ID: 0, Kind: OpWrite, Key: "x", Value: 1, Start: 1, End: 2},
		{ID: 1, Kind: OpRead, Key: "x", Value: 1, Start: 3, End: 4},
	}
	assertLinearizable(t, fresh)
}

func TestRecorderConcurrent(t *testing.T) {
	reg := NewRegister(0)
	rec := NewRecorder()
	var wg sync.WaitGroup
	const goroutines = 20
	for i := 0; i < goroutines; i++ {
		wg.Add(1)
		go func(idx int) {
			defer wg.Done()
			// Fixed per-goroutine pattern: deterministic op choice;
			// intervals are nondeterministic but linearizability must
			// hold for every interleaving the mutex register allows.
			if idx%2 == 0 {
				rec.Write(reg, idx+1)
			} else {
				rec.Read(reg)
			}
		}(i)
	}
	wg.Wait()
	hist := rec.History()
	if len(hist) != goroutines {
		t.Fatalf("history length %d, want %d", len(hist), goroutines)
	}
	if !sort.SliceIsSorted(hist, func(i, j int) bool { return hist[i].ID < hist[j].ID }) {
		t.Fatalf("history not sorted by ID: %v", hist)
	}
	for i, op := range hist {
		if op.ID != i {
			t.Fatalf("op at %d has ID %d", i, op.ID)
		}
		if op.Start >= op.End {
			t.Fatalf("op %+v has Start>=End", op)
		}
	}
	if err := ValidateHistory(hist); err != nil {
		t.Fatalf("recorded concurrent history invalid: %v", err)
	}
	assertLinearizable(t, hist)
}

// generateSequential builds a history whose generation order is a legal
// linearization: it simulates the model as it emits ops, then assigns
// intervals according to the mode (adjacent overlap or all-overlap).
func generateSequential(seed int64, n int, allOverlap bool) []Op {
	rng := rand.New(rand.NewSource(seed))
	keys := []string{"x", "y"}
	model := map[string]int{}
	ops := make([]Op, 0, n)
	for i := 0; i < n; i++ {
		key := keys[rng.Intn(len(keys))]
		var op Op
		if rng.Intn(3) == 0 {
			op = Op{ID: i, Kind: OpRead, Key: key, Value: model[key]}
		} else {
			v := rng.Intn(100) + 1
			op = Op{ID: i, Kind: OpWrite, Key: key, Value: v}
			model[key] = v
		}
		if allOverlap {
			// Every interval overlaps every other: no precedence edges,
			// so the generation order is always an admissible witness.
			op.Start = i
			op.End = 100 + i
		} else {
			// Adjacent overlap only: op i+2 is preceded by op i.
			op.Start = 2 * i
			op.End = 2*i + 3
		}
		ops = append(ops, op)
	}
	return ops
}

func TestGeneratedSequentialHistory12(t *testing.T) {
	ops := generateSequential(42, 12, false)
	// Shuffle input order: the checker must not depend on slice order.
	rng := rand.New(rand.NewSource(7))
	rng.Shuffle(len(ops), func(i, j int) { ops[i], ops[j] = ops[j], ops[i] })
	assertLinearizable(t, ops)
}

func TestHighlyConcurrent14(t *testing.T) {
	ops := generateSequential(99, 14, true)
	// Sanity: confirm generation really is all-overlapping (no precedence).
	for i := range ops {
		for j := range ops {
			if i != j && ops[j].End <= ops[i].Start {
				t.Fatalf("expected full overlap, but %d precedes %d", j, i)
			}
		}
	}
	assertLinearizable(t, ops)
}

func TestCheckerDoesNotMutateInput(t *testing.T) {
	ops := []Op{rd(1, 0, 2, 3), wr(0, 1, 1, 4)}
	before := fmt.Sprintf("%v", ops)
	assertLinearizable(t, ops)
	if fmt.Sprintf("%v", ops) != before {
		t.Fatalf("checker mutated input: %v -> %v", before, ops)
	}
}

func fixedBenchHistory() []Op {
	return generateSequential(42, 12, false)
}

func BenchmarkCheckLinearizable(b *testing.B) {
	ops := fixedBenchHistory()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		ok, _ := CheckLinearizable(ops)
		if !ok {
			b.Fatal("benchmark history must be linearizable")
		}
	}
}

func TestRecorderWithStaleRegister(t *testing.T) {
	sr := NewStaleRegister(0)
	rec := NewRecorder()

	rec.Write(sr, 42)
	sr.SetStale(true)
	if got := rec.Read(sr); got != 0 {
		t.Fatalf("stale read = %d, want 0", got)
	}
	hist := rec.History()
	assertNotLinearizable(t, hist)
}

func TestMultiKeyDecompositionScalability(t *testing.T) {
	// 4 independent keys with 8 all-overlapping ops each (32 ops total).
	// Joint search without per-key decomposition would face 32! interleavings;
	// per-key decomposition solves it instantly and produces a valid global witness.
	rng := rand.New(rand.NewSource(123))
	var ops []Op
	nextID := 0
	for kIdx := 0; kIdx < 4; kIdx++ {
		key := fmt.Sprintf("k%d", kIdx)
		val := 0
		for i := 0; i < 8; i++ {
			var op Op
			if rng.Intn(3) == 0 {
				op = Op{ID: nextID, Kind: OpRead, Key: key, Value: val, Start: i, End: 50 + i}
			} else {
				val = rng.Intn(500) + 1
				op = Op{ID: nextID, Kind: OpWrite, Key: key, Value: val, Start: i, End: 50 + i}
			}
			ops = append(ops, op)
			nextID++
		}
	}
	assertLinearizable(t, ops)
}
