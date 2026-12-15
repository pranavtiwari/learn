package sqlplan

import (
	"errors"
	"fmt"
	"math"
	"regexp"
	"sort"
	"strings"
)

// ErrNotImplemented is kept for parity with the starter API.
var ErrNotImplemented = errors.New("TODO: implement sqlplan")

// Table is an in-memory relation. Row values are int64, float64, string, or bool.
type Table struct {
	Name    string
	Columns []string
	Rows    [][]any
}

// ColumnIndex returns the index of name in t.Columns.
func (t *Table) ColumnIndex(name string) (int, bool) {
	if t == nil {
		return -1, false
	}
	for i, c := range t.Columns {
		if c == name {
			return i, true
		}
	}
	return -1, false
}

// Predicate is a single-column comparison. Op is one of =, <, <=, >, >=, <>.
type Predicate struct {
	Column string
	Op     string
	Value  any
}

func isInt(v any) (int64, bool) {
	switch n := v.(type) {
	case int:
		return int64(n), true
	case int8:
		return int64(n), true
	case int16:
		return int64(n), true
	case int32:
		return int64(n), true
	case int64:
		return n, true
	case uint:
		return int64(n), true
	case uint32:
		return int64(n), true
	case uint64:
		return int64(n), true
	}
	return 0, false
}

func isFloat(v any) (float64, bool) {
	switch n := v.(type) {
	case float32:
		return float64(n), true
	case float64:
		return n, true
	}
	return 0, false
}

func isNumeric(v any) bool {
	_, ok1 := isInt(v)
	_, ok2 := isFloat(v)
	return ok1 || ok2
}

// CompareValues returns -1, 0, or 1 as a compares to b.
// Two ints compare as int64; if either side is a float, both compare
// as float64. Strings compare lexicographically; bools order false<true.
// Any other (or mismatched) pairing is an error.
func CompareValues(a, b any) (int, error) {
	if ai, ok := isInt(a); ok {
		if bi, ok := isInt(b); ok {
			switch {
			case ai < bi:
				return -1, nil
			case ai > bi:
				return 1, nil
			default:
				return 0, nil
			}
		}
	}
	if isNumeric(a) && isNumeric(b) {
		af, _ := toFloat(a)
		bf, _ := toFloat(b)
		switch {
		case af < bf:
			return -1, nil
		case af > bf:
			return 1, nil
		default:
			return 0, nil
		}
	}
	if as, ok := a.(string); ok {
		if bs, ok := b.(string); ok {
			return strings.Compare(as, bs), nil
		}
	}
	if ab, ok := a.(bool); ok {
		if bb, ok := b.(bool); ok {
			switch {
			case ab == bb:
				return 0, nil
			case !ab && bb:
				return -1, nil
			default:
				return 1, nil
			}
		}
	}
	return 0, fmt.Errorf("sqlplan: incomparable values %T and %T", a, b)
}

func toFloat(v any) (float64, bool) {
	if f, ok := isFloat(v); ok {
		return f, true
	}
	if i, ok := isInt(v); ok {
		return float64(i), true
	}
	return 0, false
}

var validOps = map[string]bool{"=": true, "<": true, "<=": true, ">": true, ">=": true, "<>": true}

// Match reports whether rowVal satisfies pred (pred.Value is the literal).
// Unknown operators and incomparable type pairings are errors.
func Match(pred Predicate, rowVal any) (bool, error) {
	if !validOps[pred.Op] {
		return false, fmt.Errorf("sqlplan: unknown operator %q", pred.Op)
	}
	cmp, err := CompareValues(rowVal, pred.Value)
	if err != nil {
		return false, err
	}
	switch pred.Op {
	case "=":
		return cmp == 0, nil
	case "<>":
		return cmp != 0, nil
	case "<":
		return cmp < 0, nil
	case "<=":
		return cmp <= 0, nil
	case ">":
		return cmp > 0, nil
	case ">=":
		return cmp >= 0, nil
	}
	return false, fmt.Errorf("sqlplan: unknown operator %q", pred.Op)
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

// EstimateSelectivity estimates the fraction of rows matching ALL preds
// (independence assumption: per-predicate selectivities multiply):
//
//	"="           -> 1/max(1, NDV[col]); missing/non-positive NDV -> 0.1
//	<, <=, >, >=  -> 0.25
//	"<>"          -> 0.9
//
// Real planners refine this with histograms (per-range value counts);
// NDV is the zero-order histogram used here. Result is clamped to (0, 1];
// unknown operators contribute a factor of 1.
func EstimateSelectivity(stats Stats, preds []Predicate) float64 {
	sel := 1.0
	for _, p := range preds {
		switch p.Op {
		case "=":
			ndv, ok := stats.NDV[p.Column]
			if ok && ndv > 0 {
				sel *= 1.0 / float64(ndv)
			} else {
				sel *= 0.1
			}
		case "<", "<=", ">", ">=":
			sel *= 0.25
		case "<>":
			sel *= 0.9
		default:
			// Unknown operator: planner does not crash; factor 1.
		}
	}
	if sel > 1 {
		sel = 1
	}
	return sel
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

func isRangeOp(op string) bool {
	return op == "<" || op == "<=" || op == ">" || op == ">="
}

// usablePrefix returns the usable leftmost prefix of idx for preds:
// leading columns must each have an "=" predicate, optionally followed
// by ONE range-predicate column, after which the prefix stops.
func usablePrefix(idx Index, preds []Predicate) []string {
	eq := map[string]bool{}
	rng := map[string]bool{}
	for _, p := range preds {
		if p.Op == "=" {
			eq[p.Column] = true
		} else if isRangeOp(p.Op) {
			rng[p.Column] = true
		}
	}
	var usable []string
	for _, col := range idx.Columns {
		if eq[col] {
			usable = append(usable, col)
			continue
		}
		if rng[col] {
			usable = append(usable, col)
		}
		break // a range column ends the usable prefix; a miss ends it too
	}
	return usable
}

// ChoosePlan picks an access path under this documented cost model:
//
//	rowCount   = stats.RowCount, falling back to len(table.Rows)
//	seq cost   = rowCount
//	index cost = 2*log2(rowCount+1) + estimatedRows   (B-tree descent + heap fetches)
//	estimatedRows = rowCount * EstimateSelectivity(preds)   (always reported)
//
// The cheapest usable index wins only if its cost is strictly below the
// sequential-scan cost (ties prefer more usable columns, then slice order).
// A plan is covering when every selected column and every predicate column
// appears in the index, so the heap is never visited.
func ChoosePlan(table *Table, indexes []Index, preds []Predicate, stats Stats, selectedColumns []string) Plan {
	rowCount := stats.RowCount
	if rowCount <= 0 && table != nil {
		rowCount = len(table.Rows)
	}
	estRows := float64(rowCount) * EstimateSelectivity(stats, preds)
	seqCost := float64(rowCount)
	best := Plan{Kind: "seq", EstimatedRows: estRows, EstimatedCost: seqCost}

	indexCost := 2*math.Log2(float64(rowCount)+1) + estRows
	if indexCost >= seqCost {
		return best
	}
	// Predicate columns needed for a covering check.
	predCols := make(map[string]bool)
	for _, p := range preds {
		predCols[p.Column] = true
	}

	bestCost := math.Inf(1)
	bestUsable := -1
	for _, idx := range indexes {
		usable := usablePrefix(idx, preds)
		if len(usable) == 0 {
			continue
		}
		// All usable indexes share indexCost; prefer longer prefixes on ties.
		if indexCost < bestCost || (indexCost == bestCost && len(usable) > bestUsable) {
			bestCost = indexCost
			bestUsable = len(usable)
			best = Plan{
				Kind:          "index",
				IndexName:     idx.Name,
				EstimatedRows: estRows,
				EstimatedCost: indexCost,
				UsableColumns: usable,
			}
			// Covering: selected + predicate columns all in index columns.
			inIndex := make(map[string]bool, len(idx.Columns))
			for _, c := range idx.Columns {
				inIndex[c] = true
			}
			covering := true
			for _, c := range selectedColumns {
				if !inIndex[c] {
					covering = false
					break
				}
			}
			if covering {
				for c := range predCols {
					if !inIndex[c] {
						covering = false
						break
					}
				}
			}
			best.Covering = covering
		}
	}
	return best
}

// Execute returns, in original order, every row matching ALL preds.
// Unknown columns and Match errors are propagated.
func Execute(table *Table, preds []Predicate) ([][]any, error) {
	if table == nil {
		return nil, fmt.Errorf("sqlplan: nil table")
	}
	idxs := make([]int, len(preds))
	for i, p := range preds {
		idx, ok := table.ColumnIndex(p.Column)
		if !ok {
			return nil, fmt.Errorf("sqlplan: unknown column %q", p.Column)
		}
		idxs[i] = idx
	}
	out := [][]any{}
	for _, row := range table.Rows {
		matchAll := true
		for i, p := range preds {
			if idxs[i] >= len(row) {
				return nil, fmt.Errorf("sqlplan: row shorter than column %q", p.Column)
			}
			ok, err := Match(p, row[idxs[i]])
			if err != nil {
				return nil, err
			}
			if !ok {
				matchAll = false
				break
			}
		}
		if matchAll {
			out = append(out, row)
		}
	}
	return out, nil
}

// Page is one keyset page over rows sorted ascending by a unique key.
type Page struct {
	Rows       [][]any
	NextCursor any
	HasMore    bool
}

// KeysetPage returns up to limit rows whose key is > afterCursor
// (nil cursor = from the start), assuming sortedRows is sorted ascending
// by the unique key at keyColIdx. NextCursor is the key of the last
// returned row (nil if none); HasMore reports rows beyond this page.
// Unlike OFFSET pagination this never re-scans skipped rows and yields
// no duplicates/gaps when rows are inserted before the cursor.
func KeysetPage(sortedRows [][]any, keyColIdx int, afterCursor any, limit int) Page {
	page := Page{Rows: [][]any{}}
	filtered := 0
	for _, row := range sortedRows {
		if keyColIdx < 0 || keyColIdx >= len(row) {
			continue
		}
		key := row[keyColIdx]
		if afterCursor != nil {
			cmp, err := CompareValues(key, afterCursor)
			if err != nil || cmp <= 0 {
				continue
			}
		}
		filtered++
		if limit > 0 && len(page.Rows) >= limit {
			continue
		}
		if limit <= 0 {
			continue
		}
		page.Rows = append(page.Rows, row)
		page.NextCursor = key
	}
	page.HasMore = filtered > len(page.Rows)
	if len(page.Rows) == 0 {
		page.NextCursor = nil
	}
	return page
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

var (
	stringLitRe = regexp.MustCompile(`'[^']*'`)
	numberRe    = regexp.MustCompile(`[0-9]+(?:\.[0-9]+)?`)
)

// NormalizeShape crudely replaces single-quoted literals and digit
// sequences (including decimals) with "?", so queries differing only
// in literal values map to one shape — the pattern behind N+1 detection.
func NormalizeShape(sql string) string {
	s := stringLitRe.ReplaceAllString(sql, "?")
	s = numberRe.ReplaceAllString(s, "?")
	return s
}

// DetectRepeats counts records by shape (explicit Shape, else
// NormalizeShape(SQL)) and returns those with count >= minCount,
// sorted by descending count, then ascending shape. minCount <= 0
// is treated as 1.
func DetectRepeats(records []QueryRecord, minCount int) []RepeatedQuery {
	if minCount <= 0 {
		minCount = 1
	}
	counts := map[string]int{}
	for _, r := range records {
		shape := r.Shape
		if shape == "" {
			shape = NormalizeShape(r.SQL)
		}
		if shape == "" {
			continue
		}
		counts[shape]++
	}
	out := []RepeatedQuery{}
	for shape, c := range counts {
		if c >= minCount {
			out = append(out, RepeatedQuery{Shape: shape, Count: c})
		}
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].Count != out[j].Count {
			return out[i].Count > out[j].Count
		}
		return out[i].Shape < out[j].Shape
	})
	return out
}
