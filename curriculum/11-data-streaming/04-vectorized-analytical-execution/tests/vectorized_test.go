package vectorized

import (
	"math"
	"math/rand"
	"reflect"
	"testing"
)

func sample() *RecordBatch {
	b, err := NewRecordBatch(
		[]string{"a", "b", "a", "a", "b", "c"},
		[]float64{1, 2, 3, 100, 5, 7},
		[]bool{true, true, true, false, true, true},
	)
	if err != nil {
		panic(err)
	}
	return b
}

func almostEq(a, b float64) bool { return math.Abs(a-b) < 1e-9 }

func TestFiltersAndNulls(t *testing.T) {
	b := sample()
	sel, err := FilterCategory(b, "a")
	if err != nil || !reflect.DeepEqual(sel, Selection{0, 2}) { // index 3 is "a" but invalid
		t.Fatalf("cat sel=%v err=%v", sel, err)
	}
	sel, _ = FilterValueGT(b, 2)
	if !reflect.DeepEqual(sel, Selection{2, 4, 5}) { // 100 is invalid, 2 is not >2
		t.Fatalf("gt sel=%v", sel)
	}
	and := FilterAnd(Selection{0, 2, 4}, Selection{2, 4, 5})
	if !reflect.DeepEqual(and, Selection{2, 4}) {
		t.Fatalf("and=%v", and)
	}
	if got := FilterAnd(Selection{1}, Selection{2}); len(got) != 0 {
		t.Fatalf("disjoint and=%v", got)
	}
	s, err := SumValues(b, Selection{0, 2, 3})
	if err != nil || !almostEq(s, 4) { // invalid 100 skipped
		t.Fatalf("sum=%v err=%v", s, err)
	}
	s, _ = SumValues(b, nil)
	if !almostEq(s, 18) {
		t.Fatalf("sum all=%v", s)
	}
}

func TestGroupByVsRowAtATime(t *testing.T) {
	b := sample()
	got, err := GroupByCategory(b, nil)
	if err != nil {
		t.Fatal(err)
	}
	wantRef, err := RowAtATimeGroupBy(b)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(got, wantRef) {
		t.Fatalf("vectorized=%+v row=%+v", got, wantRef)
	}
	// sorted by category, invalid row excluded: a count 2 (1,3), b 2 (2,5), c 1 (7)
	if len(got) != 3 || got[0].Category != "a" || got[0].Count != 2 || !almostEq(got[0].Sum, 4) || !almostEq(got[0].Mean, 2) {
		t.Fatalf("a=%+v", got)
	}
	// filtered group-by
	sel, _ := FilterValueGT(b, 2)
	got2, _ := GroupByCategory(b, sel)
	if len(got2) != 3 || got2[0].Count != 1 || !almostEq(got2[0].Sum, 3) {
		t.Fatalf("filtered=%+v", got2)
	}
	// empty selection -> empty
	got3, _ := GroupByCategory(b, Selection{})
	if len(got3) != 0 {
		t.Fatalf("empty sel=%+v", got3)
	}
	// materialize
	m, err := Materialize(b, Selection{2, 4})
	if err != nil || m.NumRows() != 2 || m.Category[1] != "b" || !almostEq(m.Value[0], 3) {
		t.Fatalf("materialize=%+v err=%v", m, err)
	}
	m.Category[0] = "mutated"
	if b.Category[2] == "mutated" {
		t.Fatal("materialize must copy")
	}
}

func TestProcessBatchesAndRandomVsReference(t *testing.T) {
	rng := rand.New(rand.NewSource(42))
	cats := []string{"x", "y", "z"}
	var batches []*RecordBatch
	// reference accumulation for cat==y and value>10
	type acc struct {
		n int
		s float64
	}
	ref := map[string]*acc{}
	for bi := 0; bi < 5; bi++ {
		n := 200
		c := make([]string, n)
		v := make([]float64, n)
		valid := make([]bool, n)
		for i := 0; i < n; i++ {
			c[i] = cats[rng.Intn(len(cats))]
			v[i] = float64(rng.Intn(30))
			valid[i] = rng.Intn(10) != 0
			if valid[i] && c[i] == "y" && v[i] > 10 {
				a := ref[c[i]]
				if a == nil {
					a = &acc{}
					ref[c[i]] = a
				}
				a.n++
				a.s += v[i]
			}
		}
		b, err := NewRecordBatch(c, v, valid)
		if err != nil {
			t.Fatal(err)
		}
		batches = append(batches, b)
		// vectorized group-by equals row-at-a-time on each batch
		g1, _ := GroupByCategory(b, nil)
		g2, _ := RowAtATimeGroupBy(b)
		if !reflect.DeepEqual(g1, g2) {
			t.Fatalf("batch %d diverge %+v vs %+v", bi, g1, g2)
		}
	}
	got, err := ProcessBatches(batches, "y", 10)
	if err != nil {
		t.Fatal(err)
	}
	if len(ref) == 0 {
		t.Fatal("empty ref")
	}
	if len(got) != 1 || got[0].Category != "y" || got[0].Count != ref["y"].n || !almostEq(got[0].Sum, ref["y"].s) {
		t.Fatalf("process=%+v ref=%+v", got, ref["y"])
	}
	gotNone, _ := ProcessBatches(batches, "nope", 0)
	if len(gotNone) != 0 {
		t.Fatalf("no match %+v", gotNone)
	}
	gotEmpty, _ := ProcessBatches(nil, "y", 0)
	if len(gotEmpty) != 0 {
		t.Fatalf("nil batches %+v", gotEmpty)
	}
}

func TestErrors(t *testing.T) {
	if _, err := NewRecordBatch([]string{"a"}, []float64{1, 2}, []bool{true}); err == nil {
		t.Fatal("ragged constructor")
	}
	empty, _ := NewRecordBatch(nil, nil, nil)
	if empty.NumRows() != 0 {
		t.Fatal("empty rows")
	}
	g, err := GroupByCategory(empty, nil)
	if err != nil || len(g) != 0 {
		t.Fatalf("empty groupby %+v %v", g, err)
	}
	b := sample()
	if _, err := GroupByCategory(b, Selection{99}); err == nil {
		t.Fatal("oob selection")
	}
	if _, err := GroupByCategory(b, Selection{-1}); err == nil {
		t.Fatal("negative selection")
	}
	if _, err := SumValues(b, Selection{6}); err == nil {
		t.Fatal("sum oob")
	}
	if _, err := FilterValueGT(b, math.NaN()); err == nil {
		t.Fatal("NaN threshold")
	}
	var nilBatch *RecordBatch
	if _, err := FilterCategory(nilBatch, "a"); err == nil {
		t.Fatal("nil batch filter")
	}
	if _, err := GroupByCategory(nilBatch, nil); err == nil {
		t.Fatal("nil batch groupby")
	}
	if _, err := ProcessBatches([]*RecordBatch{nil}, "a", 0); err == nil {
		t.Fatal("nil batch in slice")
	}
	ragged := &RecordBatch{Category: []string{"a"}, Value: []float64{1, 2}, Valid: []bool{true, true}}
	if _, err := GroupByCategory(ragged, nil); err == nil {
		t.Fatal("ragged struct")
	}
}

func BenchmarkVectorized(b *testing.B) {
	batch := sample()
	for i := 0; i < b.N; i++ {
		s1, _ := FilterCategory(batch, "a")
		s2, _ := FilterValueGT(batch, 2)
		sel := FilterAnd(s1, s2)
		if _, err := GroupByCategory(batch, sel); err != nil {
			b.Fatal(err)
		}
	}
}

func BenchmarkRowAtATime(b *testing.B) {
	batch := sample()
	for i := 0; i < b.N; i++ {
		if _, err := RowAtATimeGroupBy(batch); err != nil {
			b.Fatal(err)
		}
	}
}
