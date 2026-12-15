package sqlplan

import (
	"math"
	"reflect"
	"testing"
)

func approx(a, b float64) bool { return math.Abs(a-b) <= 1e-6 }

func sampleTable() *Table {
	return &Table{
		Name:    "users",
		Columns: []string{"id", "score", "name", "active"},
		Rows: [][]any{
			{int64(1), 9.5, "ada", true},
			{int64(2), 7.0, "bob", false},
			{int64(3), 8.25, "cy", true},
			{int64(4), 6.5, "dee", true},
			{int64(5), 8.0, "eli", false},
		},
	}
}

func TestColumnIndex(t *testing.T) {
	tbl := sampleTable()
	if idx, ok := tbl.ColumnIndex("score"); !ok || idx != 1 {
		t.Fatalf("score: got (%d,%v), want (1,true)", idx, ok)
	}
	if idx, ok := tbl.ColumnIndex("nope"); ok {
		t.Fatalf("nope: got (%d,true), want ok=false", idx)
	}
}

func TestMatchNumericMixedAndString(t *testing.T) {
	cases := []struct {
		pred Predicate
		val  any
		want bool
	}{
		{Predicate{"score", ">=", int64(8)}, 9.5, true},    // float row vs int literal
		{Predicate{"score", ">=", int64(8)}, 7.0, false},   // "
		{Predicate{"id", ">", 1.5}, int64(2), true},        // int row vs float literal
		{Predicate{"id", "=", 2.0}, int64(2), true},        // cross-type equality
		{Predicate{"id", "<>", int64(2)}, int64(2), false}, // "
		{Predicate{"id", "<=", int64(2)}, int64(2), true},  // boundary
		{Predicate{"name", "<", "c"}, "bob", true},         // string ordering
		{Predicate{"name", "=", "ada"}, "ada", true},       //
		{Predicate{"name", "<>", "ada"}, "ada", false},     //
		{Predicate{"active", "=", true}, true, true},       //
		{Predicate{"active", "=", true}, false, false},     //
	}
	for _, c := range cases {
		got, err := Match(c.pred, c.val)
		if err != nil {
			t.Fatalf("Match(%+v,%v): err %v", c.pred, c.val, err)
		}
		if got != c.want {
			t.Fatalf("Match(%+v,%v) = %v, want %v", c.pred, c.val, got, c.want)
		}
	}
}

func TestMatchErrors(t *testing.T) {
	if _, err := Match(Predicate{"id", "!=", int64(1)}, int64(1)); err == nil {
		t.Fatal("unknown op !=: want error, got nil")
	}
	if _, err := Match(Predicate{"id", "=", "one"}, int64(1)); err == nil {
		t.Fatal("int vs string: want error, got nil")
	}
	if _, err := CompareValues(int64(1), "x"); err == nil {
		t.Fatal("CompareValues int vs string: want error, got nil")
	}
	if cmp, err := CompareValues(int64(2), 2.0); err != nil || cmp != 0 {
		t.Fatalf("CompareValues(2,2.0) = (%d,%v), want (0,nil)", cmp, err)
	}
	if cmp, _ := CompareValues("b", "a"); cmp != 1 {
		t.Fatalf(`CompareValues("b","a") = %d, want 1`, cmp)
	}
}

func TestEstimateSelectivity(t *testing.T) {
	stats := Stats{RowCount: 10000, NDV: map[string]int{"a": 100, "b": 10000}}

	if got := EstimateSelectivity(stats, []Predicate{{"a", "=", int64(1)}}); !approx(got, 0.01) {
		t.Fatalf("eq ndv=100: got %v, want 0.01", got)
	}
	if got := EstimateSelectivity(stats, []Predicate{{"a", ">=", int64(1)}}); !approx(got, 0.25) {
		t.Fatalf("range: got %v, want 0.25", got)
	}
	if got := EstimateSelectivity(stats, []Predicate{{"a", "<>", int64(1)}}); !approx(got, 0.9) {
		t.Fatalf("<>: got %v, want 0.9", got)
	}
	if got := EstimateSelectivity(stats, nil); !approx(got, 1.0) {
		t.Fatalf("no preds: got %v, want 1.0", got)
	}
	// Combined: equality (1/100) * range (0.25) = 0.0025.
	combined := []Predicate{{"a", "=", int64(1)}, {"b", ">", int64(5)}}
	if got := EstimateSelectivity(stats, combined); !approx(got, 0.0025) {
		t.Fatalf("combined: got %v, want 0.0025", got)
	}
	// Missing NDV defaults to 0.1.
	missing := Stats{RowCount: 100, NDV: map[string]int{}}
	if got := EstimateSelectivity(missing, []Predicate{{"zzz", "=", int64(1)}}); !approx(got, 0.1) {
		t.Fatalf("missing NDV: got %v, want 0.1", got)
	}
}

func plannerTable() *Table {
	return &Table{Name: "t", Columns: []string{"a", "b", "c", "d"}}
}

func TestChoosePlanLeftmostPrefixNotUsable(t *testing.T) {
	// Predicate only on b: index (a,b) cannot seek without a.
	idx := []Index{{Name: "idx_ab", Table: "t", Columns: []string{"a", "b"}}}
	stats := Stats{RowCount: 10000, NDV: map[string]int{"b": 10000}}
	plan := ChoosePlan(plannerTable(), idx, []Predicate{{"b", "=", int64(1)}}, stats, []string{"a", "b"})
	if plan.Kind != "seq" {
		t.Fatalf("pred only on b: Kind=%q, want seq (plan %+v)", plan.Kind, plan)
	}
	if len(plan.UsableColumns) != 0 || plan.Covering {
		t.Fatalf("pred only on b: usable=%v covering=%v, want []/false", plan.UsableColumns, plan.Covering)
	}
	if !approx(plan.EstimatedRows, 1) || !approx(plan.EstimatedCost, 10000) {
		t.Fatalf("est rows/cost = %v/%v, want 1/10000", plan.EstimatedRows, plan.EstimatedCost)
	}
}

func TestChoosePlanEqualityUsable(t *testing.T) {
	idx := []Index{{Name: "idx_ab", Table: "t", Columns: []string{"a", "b"}}}
	stats := Stats{RowCount: 10000, NDV: map[string]int{"a": 10000}}
	plan := ChoosePlan(plannerTable(), idx, []Predicate{{"a", "=", int64(1)}}, stats, []string{"a", "b"})
	if plan.Kind != "index" || plan.IndexName != "idx_ab" {
		t.Fatalf("a=: plan %+v, want index idx_ab", plan)
	}
	if !reflect.DeepEqual(plan.UsableColumns, []string{"a"}) {
		t.Fatalf("usable=%v, want [a]", plan.UsableColumns)
	}
	// cost = 2*log2(10001) + 1 ≈ 27.43, well below seq cost 10000.
	wantCost := 2*math.Log2(10001) + 1
	if !approx(plan.EstimatedCost, wantCost) {
		t.Fatalf("cost=%v, want %v", plan.EstimatedCost, wantCost)
	}
	if !approx(plan.EstimatedRows, 1) {
		t.Fatalf("est rows=%v, want 1", plan.EstimatedRows)
	}
}

func TestChoosePlanEqualityThenRange(t *testing.T) {
	idx := []Index{{Name: "idx_abc", Table: "t", Columns: []string{"a", "b", "c"}}}
	stats := Stats{RowCount: 10000, NDV: map[string]int{"a": 100}}
	preds := []Predicate{{"a", "=", int64(1)}, {"b", ">", int64(5)}, {"c", "=", int64(9)}}
	plan := ChoosePlan(plannerTable(), idx, preds, stats, []string{"a", "b", "c"})
	if plan.Kind != "index" {
		t.Fatalf("a=, b>: plan %+v, want index", plan)
	}
	// Range on b ends the usable prefix: c (even with "=") is not usable.
	if !reflect.DeepEqual(plan.UsableColumns, []string{"a", "b"}) {
		t.Fatalf("usable=%v, want [a b]", plan.UsableColumns)
	}
	// est = 10000 * (1/100 * 0.25 * 0.1) = 2.5 (c's NDV absent -> 0.1).
	if !approx(plan.EstimatedRows, 2.5) {
		t.Fatalf("est rows=%v, want 2.5", plan.EstimatedRows)
	}
}

func TestChoosePlanRangeOnFirstColumnStopsPrefix(t *testing.T) {
	idx := []Index{{Name: "idx_ab", Table: "t", Columns: []string{"a", "b"}}}
	stats := Stats{RowCount: 10000, NDV: map[string]int{"a": 4}}
	plan := ChoosePlan(plannerTable(), idx,
		[]Predicate{{"a", ">=", int64(1)}, {"b", "=", int64(2)}}, stats, []string{"a", "b"})
	if plan.Kind != "index" {
		t.Fatalf("a>=: plan %+v, want index (est rows 2500 < seq)", plan)
	}
	if !reflect.DeepEqual(plan.UsableColumns, []string{"a"}) {
		t.Fatalf("usable=%v, want [a] only", plan.UsableColumns)
	}
}

func TestChoosePlanCovering(t *testing.T) {
	idx := []Index{{Name: "idx_ab", Table: "t", Columns: []string{"a", "b"}}}
	stats := Stats{RowCount: 10000, NDV: map[string]int{"a": 10000}}
	preds := []Predicate{{"a", "=", int64(1)}}

	// Selected columns all inside index; predicate column a too -> covering.
	plan := ChoosePlan(plannerTable(), idx, preds, stats, []string{"a", "b"})
	if plan.Kind != "index" || !plan.Covering {
		t.Fatalf("covering case: %+v, want index+covering", plan)
	}
	// Selected d is not in the index -> heap fetch needed.
	plan = ChoosePlan(plannerTable(), idx, preds, stats, []string{"a", "d"})
	if plan.Kind != "index" || plan.Covering {
		t.Fatalf("non-covering selected: %+v, want index non-covering", plan)
	}
	// Predicate on d (not in index) also breaks covering.
	stats2 := Stats{RowCount: 10000, NDV: map[string]int{"a": 10000, "d": 10000}}
	plan = ChoosePlan(plannerTable(), idx,
		[]Predicate{{"a", "=", int64(1)}, {"d", "=", int64(2)}}, stats2, []string{"a"})
	if plan.Kind != "index" || plan.Covering {
		t.Fatalf("non-covering predicate: %+v, want index non-covering", plan)
	}
}

func TestChoosePlanLowSelectivityPrefersSeq(t *testing.T) {
	// NDV(a)=1: equality matches everything (est rows = rowcount),
	// so index cost (overhead + 10000) exceeds seq cost (10000).
	idx := []Index{{Name: "idx_a", Table: "t", Columns: []string{"a"}}}
	stats := Stats{RowCount: 10000, NDV: map[string]int{"a": 1}}
	plan := ChoosePlan(plannerTable(), idx, []Predicate{{"a", "=", int64(1)}}, stats, []string{"a"})
	if plan.Kind != "seq" {
		t.Fatalf("ndv=1: plan %+v, want seq", plan)
	}
	if !approx(plan.EstimatedRows, 10000) || !approx(plan.EstimatedCost, 10000) {
		t.Fatalf("est=%v cost=%v, want 10000/10000", plan.EstimatedRows, plan.EstimatedCost)
	}
	// No indexes at all -> seq with fallback rowCount from table when stats zero.
	plan = ChoosePlan(sampleTable(), nil, []Predicate{{"id", "=", int64(1)}}, Stats{}, []string{"id"})
	if plan.Kind != "seq" || !approx(plan.EstimatedCost, 5) {
		t.Fatalf("fallback rowcount: %+v, want seq cost 5", plan)
	}
}

func TestExecuteAgainstManualFilter(t *testing.T) {
	tbl := sampleTable()
	preds := []Predicate{
		{"score", ">=", int64(8)}, // int literal vs float rows
		{"active", "=", true},
	}
	got, err := Execute(tbl, preds)
	if err != nil {
		t.Fatalf("Execute: %v", err)
	}
	// Independent manual filter.
	var want [][]any
	for _, row := range tbl.Rows {
		score := row[1].(float64)
		active := row[3].(bool)
		if score >= 8 && active {
			want = append(want, row)
		}
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %v, want %v", got, want)
	}
	if len(got) != 2 {
		t.Fatalf("len=%d, want 2 (ada, cy)", len(got))
	}

	// No preds -> all rows, original order.
	all, err := Execute(tbl, nil)
	if err != nil || len(all) != 5 {
		t.Fatalf("no preds: len=%d err=%v, want 5", len(all), err)
	}
	// String + int/float mix.
	got, err = Execute(tbl, []Predicate{{"name", "<", "c"}, {"id", ">", 1.5}})
	if err != nil {
		t.Fatalf("Execute mixed: %v", err)
	}
	if len(got) != 1 || got[0][2] != "bob" {
		t.Fatalf("mixed filter: got %v, want [bob]", got)
	}
}

func TestExecuteErrors(t *testing.T) {
	tbl := sampleTable()
	if _, err := Execute(tbl, []Predicate{{"nope", "=", int64(1)}}); err == nil {
		t.Fatal("unknown column: want error, got nil")
	}
	if _, err := Execute(tbl, []Predicate{{"id", "!=", int64(1)}}); err == nil {
		t.Fatal("unknown op: want error, got nil")
	}
	if _, err := Execute(tbl, []Predicate{{"id", "=", "one"}}); err == nil {
		t.Fatal("type mismatch: want error, got nil")
	}
}

func sortedKeyRows(n int) [][]any {
	rows := make([][]any, n)
	for i := 0; i < n; i++ {
		rows[i] = []any{int64(i + 1), i * 10}
	}
	return rows
}

func TestKeysetPaginationPartitions(t *testing.T) {
	rows := sortedKeyRows(7)
	var seen []int64
	var cursor any
	hasMoreSeq := []bool{}
	for pageNum := 0; pageNum < 10; pageNum++ {
		page := KeysetPage(rows, 0, cursor, 2)
		hasMoreSeq = append(hasMoreSeq, page.HasMore)
		for _, r := range page.Rows {
			seen = append(seen, r[0].(int64))
		}
		if !page.HasMore {
			if len(page.Rows) > 0 {
				if page.NextCursor != page.Rows[len(page.Rows)-1][0] {
					t.Fatalf("next cursor=%v, want last key %v", page.NextCursor, page.Rows[len(page.Rows)-1][0])
				}
			}
			break
		}
		cursor = page.NextCursor
		if cursor == nil {
			t.Fatal("HasMore=true but NextCursor nil")
		}
	}
	want := []int64{1, 2, 3, 4, 5, 6, 7}
	if !reflect.DeepEqual(seen, want) {
		t.Fatalf("pages partition: got %v, want %v (no dup/gap)", seen, want)
	}
	if !reflect.DeepEqual(hasMoreSeq, []bool{true, true, true, false}) {
		t.Fatalf("hasMore seq=%v, want [true true true false]", hasMoreSeq)
	}

	// Explicit cursor start + past-the-end page.
	p := KeysetPage(rows, 0, int64(4), 2)
	if len(p.Rows) != 2 || p.Rows[0][0] != int64(5) || !p.HasMore {
		t.Fatalf("cursor=4: %+v, want keys [5 6] hasMore", p)
	}
	p = KeysetPage(rows, 0, int64(5), 2)
	if len(p.Rows) != 2 || p.Rows[0][0] != int64(6) || p.HasMore {
		t.Fatalf("cursor=5: %+v, want keys [6 7] no more", p)
	}
	p = KeysetPage(rows, 0, int64(7), 2)
	if len(p.Rows) != 0 || p.HasMore || p.NextCursor != nil {
		t.Fatalf("past end: %+v, want empty/no-more/nil cursor", p)
	}
	// String keys paginate via same comparator.
	srows := [][]any{{"a"}, {"b"}, {"c"}}
	p = KeysetPage(srows, 0, "a", 1)
	if len(p.Rows) != 1 || p.Rows[0][0] != "b" || p.NextCursor != "b" || !p.HasMore {
		t.Fatalf("string keys: %+v, want [b] cursor b hasMore", p)
	}
}

func TestNormalizeShape(t *testing.T) {
	cases := []struct{ in, want string }{
		{"SELECT * FROM users WHERE id = 42 AND name = 'bob'",
			"SELECT * FROM users WHERE id = ? AND name = ?"},
		{"SELECT * FROM t WHERE price > 3.50 AND id IN (1, 2, 300)",
			"SELECT * FROM t WHERE price > ? AND id IN (?, ?, ?)"},
		{"SELECT * FROM t WHERE name = 'a1b2'", "SELECT * FROM t WHERE name = ?"},
		{"SELECT 1", "SELECT ?"},
	}
	for _, c := range cases {
		if got := NormalizeShape(c.in); got != c.want {
			t.Fatalf("NormalizeShape(%q)=%q, want %q", c.in, got, c.want)
		}
	}
}

func TestDetectRepeats(t *testing.T) {
	records := []QueryRecord{
		{SQL: "SELECT * FROM users WHERE id = 1"},
		{SQL: "SELECT * FROM users WHERE id = 2"},
		{SQL: "SELECT * FROM users WHERE id = 99"},
		{Shape: "SELECT * FROM orders WHERE id = ?", SQL: "SELECT * FROM orders WHERE id = 7"},
		{Shape: "SELECT * FROM orders WHERE id = ?", SQL: "SELECT * FROM orders WHERE id = 8"},
		{SQL: "SELECT * FROM products"}, // count 1, filtered out at minCount=2
	}
	got := DetectRepeats(records, 2)
	want := []RepeatedQuery{
		{Shape: "SELECT * FROM users WHERE id = ?", Count: 3},
		{Shape: "SELECT * FROM orders WHERE id = ?", Count: 2},
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("DetectRepeats(min=2)=%v, want %v", got, want)
	}
	// Tie-break: equal counts sorted by shape ascending.
	tie := []QueryRecord{
		{Shape: "B"}, {Shape: "B"}, {Shape: "A"}, {Shape: "A"},
	}
	got = DetectRepeats(tie, 2)
	want = []RepeatedQuery{{Shape: "A", Count: 2}, {Shape: "B", Count: 2}}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("tie-break: got %v, want %v", got, want)
	}
	if got := DetectRepeats(records, 100); len(got) != 0 {
		t.Fatalf("min=100: got %v, want empty", got)
	}
}

func BenchmarkExecute(b *testing.B) {
	tbl := &Table{Name: "t", Columns: []string{"id", "score", "name"}}
	for i := 0; i < 1000; i++ {
		tbl.Rows = append(tbl.Rows, []any{int64(i), float64(i % 10), "x"})
	}
	preds := []Predicate{{"score", ">=", int64(8)}}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		rows, err := Execute(tbl, preds)
		if err != nil {
			b.Fatal(err)
		}
		_ = rows
	}
}

func BenchmarkChoosePlan(b *testing.B) {
	tbl := plannerTable()
	idx := []Index{{Name: "idx_ab", Table: "t", Columns: []string{"a", "b"}}}
	stats := Stats{RowCount: 10000, NDV: map[string]int{"a": 10000}}
	preds := []Predicate{{"a", "=", int64(1)}}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_ = ChoosePlan(tbl, idx, preds, stats, []string{"a", "b"})
	}
}
