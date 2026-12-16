package parquet

import (
	"math/rand"
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

func sampleTable() Table {
	return Table{
		Schema: []ColumnSchema{{Name: "id", Type: Int64Col}, {Name: "city", Type: StringCol}, {Name: "active", Type: BoolCol}},
		Columns: [][]Value{
			{IntValue(1), IntValue(2), NullValue(), IntValue(4), IntValue(5)},
			{StrValue("oslo"), StrValue("oslo"), StrValue("bergen"), StrValue("oslo"), NullValue()},
			{BoolValue(true), BoolValue(false), BoolValue(true), BoolValue(true), BoolValue(false)},
		},
	}
}

func writeOpen(t *testing.T, tbl Table, rg int) (*File, string) {
	t.Helper()
	path := filepath.Join(t.TempDir(), "t.mpq")
	if err := WriteFile(path, tbl, rg); err != nil {
		t.Fatalf("WriteFile: %v", err)
	}
	f, err := Open(path)
	if err != nil {
		t.Fatalf("Open: %v", err)
	}
	return f, path
}

func TestRoundTripAndProjection(t *testing.T) {
	f, _ := writeOpen(t, sampleTable(), 2)
	if f.NumRows() != 5 || f.RowGroupCount() != 3 {
		t.Fatalf("rows=%d groups=%d", f.NumRows(), f.RowGroupCount())
	}
	if len(f.Schema()) != 3 || f.Schema()[1].Name != "city" {
		t.Fatalf("schema %+v", f.Schema())
	}
	got, err := f.Scan(nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(got.Columns, sampleTable().Columns) {
		t.Fatalf("roundtrip mismatch\ngot=%+v\nwant=%+v", got.Columns, sampleTable().Columns)
	}
	proj, err := f.Scan([]string{"city"}, nil)
	if err != nil || len(proj.Columns) != 1 || proj.NumRows() != 5 || proj.Columns[0][2] != StrValue("bergen") {
		t.Fatalf("proj %+v err %v", proj, err)
	}
}

func TestPredicatePushdownResults(t *testing.T) {
	f, _ := writeOpen(t, sampleTable(), 2)
	cases := []struct {
		pred Predicate
		want []int64 // ids where id present and matches (for city/active cases check row count separately)
		rows int
	}{
		{Predicate{"id", OpGt, IntValue(2)}, []int64{4, 5}, 2}, // null id excluded
		{Predicate{"id", OpEq, IntValue(99)}, nil, 0},
		{Predicate{"id", OpLte, IntValue(2)}, []int64{1, 2}, 2},
		{Predicate{"city", OpEq, StrValue("oslo")}, []int64{1, 2, 4}, 3},
		{Predicate{"city", OpLt, StrValue("bergen")}, nil, 0},
		{Predicate{"active", OpEq, BoolValue(true)}, []int64{1, 4}, 2}, // id null row3 excluded from want list whose id is null: rows with active true are 1,3,4 => 3 rows; id list skips null
	}
	for i, c := range cases {
		_ = i
		got, err := f.Scan([]string{"id"}, &c.pred)
		if err != nil {
			t.Fatalf("%+v: %v", c.pred, err)
		}
		// for active case expected rows =3 not 2; adjust generic check below by predicate
		expRows := c.rows
		if c.pred.Column == "active" {
			expRows = 3
		}
		if got.NumRows() != expRows {
			t.Fatalf("%+v rows=%d want %d cols=%+v", c.pred, got.NumRows(), expRows, got.Columns)
		}
		for _, id := range c.want {
			found := false
			for _, v := range got.Columns[0] {
				if !v.Null && v.I == id {
					found = true
				}
			}
			if !found {
				t.Fatalf("%+v missing id %d in %+v", c.pred, id, got.Columns[0])
			}
		}
	}
	// zone-map stats
	metas := f.RowGroups()
	if len(metas) != 3 || metas[0].Stats[0].Min.I != 1 || metas[0].Stats[0].Max.I != 2 {
		t.Fatalf("metas %+v", metas)
	}
	if metas[1].Stats[0].NullCount != 1 {
		t.Fatalf("nullcount %+v", metas[1].Stats[0])
	}
}

func TestEmptyAndErrors(t *testing.T) {
	empty := Table{Schema: []ColumnSchema{{Name: "id", Type: Int64Col}}, Columns: [][]Value{{}}}
	f, _ := writeOpen(t, empty, 10)
	if f.NumRows() != 0 || f.RowGroupCount() != 1 {
		t.Fatalf("empty rows=%d groups=%d", f.NumRows(), f.RowGroupCount())
	}
	got, _ := f.Scan(nil, nil)
	if got.NumRows() != 0 {
		t.Fatalf("empty scan %d", got.NumRows())
	}
	dir := t.TempDir()
	bad := sampleTable()
	if err := WriteFile(filepath.Join(dir, "x"), bad, 0); err == nil {
		t.Fatal("rg=0 should error")
	}
	bad.Columns[0] = bad.Columns[0][:2]
	if err := WriteFile(filepath.Join(dir, "x"), bad, 2); err == nil {
		t.Fatal("ragged should error")
	}
	bad2 := sampleTable()
	bad2.Columns[0][0] = StrValue("no")
	if err := WriteFile(filepath.Join(dir, "x"), bad2, 2); err == nil {
		t.Fatal("type mismatch should error")
	}
	if _, err := f.Scan([]string{"nope"}, nil); err == nil {
		t.Fatal("bad projection")
	}
	if _, err := f.Scan(nil, &Predicate{Column: "nope", Op: OpEq, Value: IntValue(1)}); err == nil {
		t.Fatal("bad predicate col")
	}
	if _, err := f.Scan(nil, &Predicate{Column: "id", Op: OpEq, Value: StrValue("x")}); err == nil {
		t.Fatal("bad predicate type")
	}
	if _, err := Open(filepath.Join(dir, "missing")); err == nil {
		t.Fatal("missing file")
	}
	// corrupt: truncate a valid file
	_, path := writeOpen(t, sampleTable(), 2)
	data, _ := os.ReadFile(path)
	os.WriteFile(path, data[:len(data)/2], 0o644)
	if _, err := Open(path); err == nil {
		t.Fatal("truncated should error")
	}
	// flip a payload byte (CRC must catch)
	_, path2 := writeOpen(t, sampleTable(), 2)
	data, _ = os.ReadFile(path2)
	data[12] ^= 0xFF
	os.WriteFile(path2, data, 0o644)
	if _, err := Open(path2); err == nil {
		t.Fatal("corrupted payload should error")
	}
}

func TestRandomRoundTripVsReference(t *testing.T) {
	rng := rand.New(rand.NewSource(42))
	n := 500
	ids := make([]Value, n)
	cities := []string{"a", "b", "c"}
	cs := make([]Value, n)
	for i := 0; i < n; i++ {
		if rng.Intn(10) == 0 {
			ids[i] = NullValue()
		} else {
			ids[i] = IntValue(int64(rng.Intn(20)))
		}
		if rng.Intn(10) == 0 {
			cs[i] = NullValue()
		} else {
			cs[i] = StrValue(cities[rng.Intn(len(cities))])
		}
	}
	tbl := Table{Schema: []ColumnSchema{{Name: "id", Type: Int64Col}, {Name: "city", Type: StringCol}}, Columns: [][]Value{ids, cs}}
	f, _ := writeOpen(t, tbl, 64)
	got, err := f.Scan(nil, &Predicate{"id", OpGte, IntValue(10)})
	if err != nil {
		t.Fatal(err)
	}
	want := 0
	for _, v := range ids {
		if !v.Null && v.I >= 10 {
			want++
		}
	}
	if got.NumRows() != want {
		t.Fatalf("rows %d want %d", got.NumRows(), want)
	}
	// verify surviving rows match reference in order
	wi := 0
	for _, v := range ids {
		if v.Null || v.I < 10 {
			continue
		}
		if got.Columns[0][wi] != v {
			t.Fatalf("row %d mismatch", wi)
		}
		wi++
	}
	// repetitive dictionary encoding: file should be far smaller than naive, just sanity < 5 bytes/row
	_, path := writeOpen(t, tbl, 1000)
	info, _ := os.Stat(path)
	if info.Size() > int64(8*n) {
		t.Fatalf("encoded size %d too large for %d rows", info.Size(), n)
	}
}

func BenchmarkWriteScan(b *testing.B) {
	path := filepath.Join(b.TempDir(), "b.mpq")
	tbl := sampleTable()
	for i := 0; i < b.N; i++ {
		if err := WriteFile(path, tbl, 2); err != nil {
			b.Fatal(err)
		}
		f, err := Open(path)
		if err != nil {
			b.Fatal(err)
		}
		if _, err := f.Scan(nil, &Predicate{"id", OpGt, IntValue(2)}); err != nil {
			b.Fatal(err)
		}
	}
}
