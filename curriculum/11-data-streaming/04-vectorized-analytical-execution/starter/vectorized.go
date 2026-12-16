package vectorized

import (
	"errors"
	"fmt"
	"math"
	"sort"
)

var (
	ErrNotImplemented = errors.New("TODO: not implemented")
	ErrInvalidInput   = errors.New("invalid input")
)

// RecordBatch is a columnar batch: parallel slices, row i = (Category[i], Value[i], Valid[i]).
// Valid[i]==false means Value[i] is a null and must be skipped by aggregations.
type RecordBatch struct {
	Category []string
	Value    []float64
	Valid    []bool
}

func NewRecordBatch(category []string, value []float64, valid []bool) (*RecordBatch, error) {
	if len(category) != len(value) || len(category) != len(valid) {
		return nil, fmt.Errorf("%w: ragged batch columns cat=%d val=%d valid=%d", ErrInvalidInput, len(category), len(value), len(valid))
	}
	return &RecordBatch{
		Category: append([]string(nil), category...),
		Value:    append([]float64(nil), value...),
		Valid:    append([]bool(nil), valid...),
	}, nil
}

// Selection is a selection vector: row indices into a batch, in increasing order.
type Selection []int32

func (s Selection) Len() int { return len(s) }

type GroupResult struct {
	Category string
	Count    int // valid rows aggregated
	Sum      float64
	Min      float64
	Max      float64
	Mean     float64
}

func (b *RecordBatch) NumRows() int {
	if b == nil {
		return 0
	}
	return len(b.Value)
}

func (b *RecordBatch) validate() error {
	_ = b
	_ = math.NaN
	_ = sort.Strings
	return ErrNotImplemented
}

// FilterCategory returns indices of rows whose category equals cat and are valid.
func FilterCategory(b *RecordBatch, cat string) (Selection, error) {
	_ = b
	_ = cat
	return nil, ErrNotImplemented
}

// FilterValueGT returns indices of valid rows with Value > threshold.
func FilterValueGT(b *RecordBatch, threshold float64) (Selection, error) {
	_ = b
	_ = threshold
	return nil, ErrNotImplemented
}

// FilterAnd intersects two selection vectors (both assumed sorted ascending).
func FilterAnd(a, b Selection) Selection {
	out := Selection{}
	i, j := 0, 0
	for i < len(a) && j < len(b) {
		if a[i] == b[j] {
			out = append(out, a[i])
			i++
			j++
		} else if a[i] < b[j] {
			i++
		} else {
			j++
		}
	}
	return out
}

type agg struct {
	count int
	sum   float64
	min   float64
	max   float64
}

// GroupByCategory aggregates valid rows selected by sel (nil sel = all rows).
// Results are sorted by category. Empty selection -> empty result.
func GroupByCategory(b *RecordBatch, sel Selection) ([]GroupResult, error) {
	_ = b
	_ = sel
	return nil, ErrNotImplemented
}

func finishGroups(groups map[string]*agg) []GroupResult {
	out := make([]GroupResult, 0, len(groups))
	for c, a := range groups {
		gr := GroupResult{Category: c, Count: a.count, Sum: a.sum, Min: a.min, Max: a.max}
		if a.count > 0 {
			gr.Mean = a.sum / float64(a.count)
		}
		out = append(out, gr)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Category < out[j].Category })
	return out
}

// SumValues sums valid values in sel (nil = all). Invalid rows in sel are skipped.
func SumValues(b *RecordBatch, sel Selection) (float64, error) {
	_ = b
	_ = sel
	return 0, ErrNotImplemented
}

// Materialize copies selected rows into a new batch (nil sel = copy all).
func Materialize(b *RecordBatch, sel Selection) (*RecordBatch, error) {
	_ = b
	_ = sel
	return nil, ErrNotImplemented
}

// ProcessBatches runs filter (category == cat AND value > threshold) then
// group-by-category over each batch, combining results across batches.
func ProcessBatches(batches []*RecordBatch, cat string, threshold float64) ([]GroupResult, error) {
	_ = batches
	_ = cat
	_ = threshold
	return nil, ErrNotImplemented
}

// RowAtATimeGroupBy is the reference tuple-at-a-time implementation:
// identical results to GroupByCategory(b, nil) but processes whole rows.
func RowAtATimeGroupBy(b *RecordBatch) ([]GroupResult, error) {
	_ = b
	return nil, ErrNotImplemented
}
