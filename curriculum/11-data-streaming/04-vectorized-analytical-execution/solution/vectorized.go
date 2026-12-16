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
	if b == nil {
		return fmt.Errorf("%w: nil batch", ErrInvalidInput)
	}
	if len(b.Category) != len(b.Value) || len(b.Category) != len(b.Valid) {
		return fmt.Errorf("%w: ragged batch", ErrInvalidInput)
	}
	return nil
}

// FilterCategory returns indices of rows whose category equals cat and are valid.
func FilterCategory(b *RecordBatch, cat string) (Selection, error) {
	if err := b.validate(); err != nil {
		return nil, err
	}
	sel := Selection{}
	for i := range b.Value {
		if b.Valid[i] && b.Category[i] == cat {
			sel = append(sel, int32(i))
		}
	}
	return sel, nil
}

// FilterValueGT returns indices of valid rows with Value > threshold.
func FilterValueGT(b *RecordBatch, threshold float64) (Selection, error) {
	if err := b.validate(); err != nil {
		return nil, err
	}
	if math.IsNaN(threshold) {
		return nil, fmt.Errorf("%w: NaN threshold", ErrInvalidInput)
	}
	sel := Selection{}
	for i, v := range b.Value {
		if b.Valid[i] && v > threshold {
			sel = append(sel, int32(i))
		}
	}
	return sel, nil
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
	if err := b.validate(); err != nil {
		return nil, err
	}
	groups := map[string]*agg{}
	add := func(i int) {
		if !b.Valid[i] {
			return
		}
		c := b.Category[i]
		a, ok := groups[c]
		if !ok {
			a = &agg{min: b.Value[i], max: b.Value[i]}
			groups[c] = a
		}
		a.count++
		a.sum += b.Value[i]
		if b.Value[i] < a.min {
			a.min = b.Value[i]
		}
		if b.Value[i] > a.max {
			a.max = b.Value[i]
		}
	}
	if sel == nil {
		for i := range b.Value {
			add(i)
		}
	} else {
		for _, idx := range sel {
			if idx < 0 || int(idx) >= len(b.Value) {
				return nil, fmt.Errorf("%w: selection index %d out of range", ErrInvalidInput, idx)
			}
			add(int(idx))
		}
	}
	return finishGroups(groups), nil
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
	if err := b.validate(); err != nil {
		return 0, err
	}
	var s float64
	if sel == nil {
		for i := range b.Value {
			if b.Valid[i] {
				s += b.Value[i]
			}
		}
		return s, nil
	}
	for _, idx := range sel {
		if idx < 0 || int(idx) >= len(b.Value) {
			return 0, fmt.Errorf("%w: selection index out of range", ErrInvalidInput)
		}
		if b.Valid[idx] {
			s += b.Value[idx]
		}
	}
	return s, nil
}

// Materialize copies selected rows into a new batch (nil sel = copy all).
func Materialize(b *RecordBatch, sel Selection) (*RecordBatch, error) {
	if err := b.validate(); err != nil {
		return nil, err
	}
	nb := &RecordBatch{}
	push := func(i int) {
		nb.Category = append(nb.Category, b.Category[i])
		nb.Value = append(nb.Value, b.Value[i])
		nb.Valid = append(nb.Valid, b.Valid[i])
	}
	if sel == nil {
		for i := range b.Value {
			push(i)
		}
		return nb, nil
	}
	for _, idx := range sel {
		if idx < 0 || int(idx) >= len(b.Value) {
			return nil, fmt.Errorf("%w: selection index out of range", ErrInvalidInput)
		}
		push(int(idx))
	}
	return nb, nil
}

// ProcessBatches runs filter (category == cat AND value > threshold) then
// group-by-category over each batch, combining results across batches.
func ProcessBatches(batches []*RecordBatch, cat string, threshold float64) ([]GroupResult, error) {
	combined := map[string]*agg{}
	for _, b := range batches {
		if b == nil {
			return nil, fmt.Errorf("%w: nil batch in slice", ErrInvalidInput)
		}
		s1, err := FilterCategory(b, cat)
		if err != nil {
			return nil, err
		}
		s2, err := FilterValueGT(b, threshold)
		if err != nil {
			return nil, err
		}
		sel := FilterAnd(s1, s2)
		for _, idx := range sel {
			c := b.Category[idx]
			a, ok := combined[c]
			if !ok {
				a = &agg{min: b.Value[idx], max: b.Value[idx]}
				combined[c] = a
			}
			a.count++
			a.sum += b.Value[idx]
			if b.Value[idx] < a.min {
				a.min = b.Value[idx]
			}
			if b.Value[idx] > a.max {
				a.max = b.Value[idx]
			}
		}
	}
	return finishGroups(combined), nil
}

// RowAtATimeGroupBy is the reference tuple-at-a-time implementation:
// identical results to GroupByCategory(b, nil) but processes whole rows.
func RowAtATimeGroupBy(b *RecordBatch) ([]GroupResult, error) {
	if err := b.validate(); err != nil {
		return nil, err
	}
	type row struct {
		cat string
		val float64
		ok  bool
	}
	rows := make([]row, b.NumRows())
	for i := range rows {
		rows[i] = row{b.Category[i], b.Value[i], b.Valid[i]}
	}
	groups := map[string]*agg{}
	for _, r := range rows {
		if !r.ok {
			continue
		}
		a, ok := groups[r.cat]
		if !ok {
			a = &agg{min: r.val, max: r.val}
			groups[r.cat] = a
		}
		a.count++
		a.sum += r.val
		if r.val < a.min {
			a.min = r.val
		}
		if r.val > a.max {
			a.max = r.val
		}
	}
	return finishGroups(groups), nil
}
