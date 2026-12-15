package sqlplan

import "errors"

// ErrNotImplemented is returned by every starter stub.
var ErrNotImplemented = errors.New("TODO: implement sqlplan")

// Table is an in-memory relation. Row values are int64, float64, string, or bool.
type Table struct {
	Name    string
	Columns []string
	Rows    [][]any
}

// ColumnIndex returns the index of name in t.Columns.
func (t *Table) ColumnIndex(name string) (int, bool) {
	_ = name
	return 0, false
}

// Predicate is a single-column comparison. Op is one of =, <, <=, >, >=, <>.
type Predicate struct {
	Column string
	Op     string
	Value  any
}

// Match reports whether rowVal satisfies pred. Numeric int64/float64
// values compare across types (as float64 if either is float).
func Match(pred Predicate, rowVal any) (bool, error) {
	return false, ErrNotImplemented
}

// CompareValues returns -1, 0, or 1 as a compares to b.
// Numeric and string values are supported.
func CompareValues(a, b any) (int, error) {
	return 0, ErrNotImplemented
}

// Index is a (possibly composite) index on a table.
type Index struct {
	Name    string
	Table   string
	Columns []string
}

// Stats carries planner statistics. NDV is distinct values per column.
type Stats struct {
	RowCount int
	NDV      map[string]int
}

// EstimateSelectivity estimates the fraction of rows matching all preds.
// NDV missing for an equality predicate defaults to selectivity 0.1.
func EstimateSelectivity(stats Stats, preds []Predicate) float64 {
	return 0
}

// Plan is a chosen access path. Kind is "index" or "seq".
type Plan struct {
	Kind          string
	IndexName     string
	EstimatedRows float64
	EstimatedCost float64
	Covering      bool
	UsableColumns []string
}

// ChoosePlan picks the cheapest usable index plan, or a sequential scan.
func ChoosePlan(table *Table, indexes []Index, preds []Predicate, stats Stats, selectedColumns []string) Plan {
	return Plan{}
}

// Execute returns, in original order, every row matching ALL preds.
func Execute(table *Table, preds []Predicate) ([][]any, error) {
	return nil, ErrNotImplemented
}

// Page is one keyset page over rows sorted ascending by a unique key.
type Page struct {
	Rows       [][]any
	NextCursor any
	HasMore    bool
}

// KeysetPage returns up to limit rows with key > afterCursor (nil = start).
func KeysetPage(sortedRows [][]any, keyColIdx int, afterCursor any, limit int) Page {
	return Page{}
}

// QueryRecord is one executed query. Shape may be empty, in which case
// NormalizeShape(SQL) is used.
type QueryRecord struct {
	Shape string
	SQL   string
}

// RepeatedQuery is a query shape seen Count times.
type RepeatedQuery struct {
	Shape string
	Count int
}

// NormalizeShape replaces numeric and single-quoted literals with "?".
func NormalizeShape(sql string) string {
	return ""
}

// DetectRepeats returns shapes occurring at least minCount times,
// sorted by descending count, then ascending shape.
func DetectRepeats(records []QueryRecord, minCount int) []RepeatedQuery {
	return nil
}
