package volcano

import (
	"cmp"
	"errors"
	"fmt"
	"maps"
	"math"
	"slices"
	"sort"
	"strconv"
	"strings"
)

// Row represents a single relational tuple.
type Row map[string]any

// Operator is the pull-based Volcano iterator interface.
type Operator interface {
	Open() error
	Next() (Row, bool, error)
	Close() error
}

// AggFunc specifies an aggregate operation.
type AggFunc string

const (
	AggCount AggFunc = "COUNT"
	AggSum   AggFunc = "SUM"
	AggAvg   AggFunc = "AVG"
	AggMin   AggFunc = "MIN"
	AggMax   AggFunc = "MAX"
)

// AggSpec defines a single aggregation output column.
type AggSpec struct {
	Func AggFunc
	Col  string
	As   string
}

// PlanKind identifies a logical query plan node.
type PlanKind string

const (
	PlanScan    PlanKind = "SCAN"
	PlanFilter  PlanKind = "FILTER"
	PlanProject PlanKind = "PROJECT"
	PlanJoin    PlanKind = "JOIN"
)

// PlanNode is a tree node in a logical query plan.
type PlanNode struct {
	Kind         PlanKind
	Rows         []Row
	Cols         []string
	Predicate    func(Row) bool
	RequiredCols []string
	LeftKey      string
	RightKey     string
	Left         *PlanNode
	Right        *PlanNode
	ScanHook     func(Row)
}

func keyString(v any) string {
	switch typeRank(v) {
	case 0:
		return "nil:"
	case 1:
		return fmt.Sprintf("bool:%t", v.(bool))
	case 2:
		f, _ := toFloat(v)
		if f == 0 {
			f = 0 // normalize -0.0 to +0.0
		}
		return "num:" + strconv.FormatUint(math.Float64bits(f), 16)
	case 3:
		return "str:" + v.(string)
	default:
		return fmt.Sprintf("other:%T:%v", v, v)
	}
}

func typeRank(v any) int {
	if v == nil {
		return 0
	}
	if _, ok := v.(bool); ok {
		return 1
	}
	if _, ok := toFloat(v); ok {
		return 2
	}
	if _, ok := v.(string); ok {
		return 3
	}
	return 4
}

func toFloat(v any) (float64, bool) {
	switch x := v.(type) {
	case int:
		return float64(x), true
	case int64:
		return float64(x), true
	case float64:
		return x, true
	case float32:
		return float64(x), true
	default:
		return 0, false
	}
}

func compareValues(a, b any) int {
	ra, rb := typeRank(a), typeRank(b)
	if ra != rb {
		return cmp.Compare(ra, rb)
	}
	switch ra {
	case 0:
		return 0
	case 1:
		ba, bb := a.(bool), b.(bool)
		if ba == bb {
			return 0
		}
		if !ba {
			return -1
		}
		return 1
	case 2:
		fa, _ := toFloat(a)
		fb, _ := toFloat(b)
		return cmp.Compare(fa, fb)
	case 3:
		return strings.Compare(a.(string), b.(string))
	default:
		ta, tb := fmt.Sprintf("%T", a), fmt.Sprintf("%T", b)
		if ta != tb {
			return strings.Compare(ta, tb)
		}
		return strings.Compare(fmt.Sprint(a), fmt.Sprint(b))
	}
}

func mergeRows(left, right Row) Row {
	out := maps.Clone(left)
	if out == nil {
		out = Row{}
	}
	for k, v := range right {
		out[k] = v
	}
	return out
}

// ---------------------------------------------------------------------------
// SeqScan
// ---------------------------------------------------------------------------
type seqScanOp struct {
	rows  []Row
	hooks []func(Row)
	idx   int
}

// NewSeqScan scans a slice of rows, invoking optional hooks on each yielded row.
func NewSeqScan(rows []Row, hooks ...func(Row)) Operator {
	return &seqScanOp{rows: rows, hooks: hooks}
}

func (s *seqScanOp) Open() error {
	s.idx = 0
	return nil
}

func (s *seqScanOp) Next() (Row, bool, error) {
	if s.idx >= len(s.rows) {
		return nil, false, nil
	}
	r := maps.Clone(s.rows[s.idx])
	s.idx++
	for _, h := range s.hooks {
		if h != nil {
			h(r)
		}
	}
	return r, true, nil
}

func (s *seqScanOp) Close() error { return nil }

// ---------------------------------------------------------------------------
// Filter
// ---------------------------------------------------------------------------
type filterOp struct {
	child Operator
	pred  func(Row) bool
}

// NewFilter yields rows from child satisfying pred.
func NewFilter(child Operator, pred func(Row) bool) Operator {
	return &filterOp{child: child, pred: pred}
}

func (f *filterOp) Open() error  { return f.child.Open() }
func (f *filterOp) Close() error { return f.child.Close() }
func (f *filterOp) Next() (Row, bool, error) {
	for {
		r, ok, err := f.child.Next()
		if err != nil || !ok {
			return nil, ok, err
		}
		if f.pred == nil || f.pred(r) {
			return r, true, nil
		}
	}
}

// ---------------------------------------------------------------------------
// Project
// ---------------------------------------------------------------------------
type projectOp struct {
	child Operator
	cols  []string
}

// NewProject yields rows containing only cols.
func NewProject(child Operator, cols []string) Operator {
	return &projectOp{child: child, cols: slices.Clone(cols)}
}

func (p *projectOp) Open() error  { return p.child.Open() }
func (p *projectOp) Close() error { return p.child.Close() }
func (p *projectOp) Next() (Row, bool, error) {
	r, ok, err := p.child.Next()
	if err != nil || !ok {
		return nil, ok, err
	}
	out := make(Row, len(p.cols))
	for _, c := range p.cols {
		if v, exists := r[c]; exists {
			out[c] = v
		}
	}
	return out, true, nil
}

// ---------------------------------------------------------------------------
// HashJoin
// ---------------------------------------------------------------------------
type hashJoinOp struct {
	left, right        Operator
	leftKey, rightKey  string
	hashTable          map[string][]Row
	curRight           Row
	curMatches         []Row
	matchIdx           int
}

// NewHashJoin performs an inner equi-join building a hash table on left.
func NewHashJoin(left, right Operator, leftKey, rightKey string) Operator {
	return &hashJoinOp{left: left, right: right, leftKey: leftKey, rightKey: rightKey}
}

func (h *hashJoinOp) Open() error {
	h.hashTable = make(map[string][]Row)
	h.curMatches = nil
	h.matchIdx = 0

	if err := h.left.Open(); err != nil {
		return err
	}
	for {
		r, ok, err := h.left.Next()
		if err != nil {
			_ = h.left.Close()
			return err
		}
		if !ok {
			break
		}
		if v, exists := r[h.leftKey]; exists && v != nil {
			ks := keyString(v)
			h.hashTable[ks] = append(h.hashTable[ks], r)
		}
	}
	if err := h.left.Close(); err != nil {
		return err
	}
	return h.right.Open()
}

func (h *hashJoinOp) Next() (Row, bool, error) {
	for {
		if h.matchIdx < len(h.curMatches) {
			joined := mergeRows(h.curMatches[h.matchIdx], h.curRight)
			h.matchIdx++
			return joined, true, nil
		}
		r, ok, err := h.right.Next()
		if err != nil || !ok {
			return nil, ok, err
		}
		v, exists := r[h.rightKey]
		if !exists || v == nil {
			continue
		}
		matches := h.hashTable[keyString(v)]
		if len(matches) == 0 {
			continue
		}
		h.curRight = r
		h.curMatches = matches
		h.matchIdx = 0
	}
}

func (h *hashJoinOp) Close() error { return h.right.Close() }

// ---------------------------------------------------------------------------
// SortMergeJoin
// ---------------------------------------------------------------------------
type sortMergeJoinOp struct {
	left, right       Operator
	leftKey, rightKey string
	results           []Row
	idx               int
}

// NewSortMergeJoin performs an inner equi-join by sorting both sides.
func NewSortMergeJoin(left, right Operator, leftKey, rightKey string) Operator {
	return &sortMergeJoinOp{left: left, right: right, leftKey: leftKey, rightKey: rightKey}
}

func drainOp(op Operator) ([]Row, error) {
	if err := op.Open(); err != nil {
		return nil, err
	}
	defer op.Close()
	var rows []Row
	for {
		r, ok, err := op.Next()
		if err != nil {
			return nil, err
		}
		if !ok {
			return rows, nil
		}
		rows = append(rows, r)
	}
}

func (s *sortMergeJoinOp) Open() error {
	leftRows, err := drainOp(s.left)
	if err != nil {
		return err
	}
	rightRows, err := drainOp(s.right)
	if err != nil {
		return err
	}

	sort.SliceStable(leftRows, func(i, j int) bool {
		return compareValues(leftRows[i][s.leftKey], leftRows[j][s.leftKey]) < 0
	})
	sort.SliceStable(rightRows, func(i, j int) bool {
		return compareValues(rightRows[i][s.rightKey], rightRows[j][s.rightKey]) < 0
	})

	s.results = nil
	s.idx = 0

	i, j := 0, 0
	for i < len(leftRows) && j < len(rightRows) {
		lv := leftRows[i][s.leftKey]
		rv := rightRows[j][s.rightKey]
		if lv == nil {
			i++
			continue
		}
		if rv == nil {
			j++
			continue
		}
		c := compareValues(lv, rv)
		if c < 0 {
			i++
		} else if c > 0 {
			j++
		} else {
			iEnd := i + 1
			for iEnd < len(leftRows) && compareValues(leftRows[iEnd][s.leftKey], lv) == 0 {
				iEnd++
			}
			jEnd := j + 1
			for jEnd < len(rightRows) && compareValues(rightRows[jEnd][s.rightKey], rv) == 0 {
				jEnd++
			}
			for li := i; li < iEnd; li++ {
				for rj := j; rj < jEnd; rj++ {
					s.results = append(s.results, mergeRows(leftRows[li], rightRows[rj]))
				}
			}
			i = iEnd
			j = jEnd
		}
	}
	return nil
}

func (s *sortMergeJoinOp) Next() (Row, bool, error) {
	if s.idx >= len(s.results) {
		return nil, false, nil
	}
	r := s.results[s.idx]
	s.idx++
	return r, true, nil
}

func (s *sortMergeJoinOp) Close() error { return nil }

// ---------------------------------------------------------------------------
// Aggregate
// ---------------------------------------------------------------------------
type aggOp struct {
	child   Operator
	groupBy []string
	aggs    []AggSpec
	results []Row
	idx     int
}

// NewAggregate groups rows by groupBy columns and evaluates aggs.
func NewAggregate(child Operator, groupBy []string, aggs []AggSpec) Operator {
	return &aggOp{child: child, groupBy: slices.Clone(groupBy), aggs: slices.Clone(aggs)}
}

type aggState struct {
	groupVals Row
	counts    []int
	numCounts []int
	sums      []float64
	mins      []any
	maxs      []any
	hasVal    []bool
}

func (a *aggOp) Open() error {
	rows, err := drainOp(a.child)
	if err != nil {
		return err
	}

	order := []string{}
	groups := make(map[string]*aggState)

	for _, r := range rows {
		var kb strings.Builder
		gVals := make(Row, len(a.groupBy))
		for _, g := range a.groupBy {
			gVals[g] = r[g]
			part := keyString(r[g])
			fmt.Fprintf(&kb, "%d:%s;", len(part), part)
		}
		gk := kb.String()
		st, ok := groups[gk]
		if !ok {
			st = &aggState{
				groupVals: gVals,
				counts:    make([]int, len(a.aggs)),
				numCounts: make([]int, len(a.aggs)),
				sums:      make([]float64, len(a.aggs)),
				mins:      make([]any, len(a.aggs)),
				maxs:      make([]any, len(a.aggs)),
				hasVal:    make([]bool, len(a.aggs)),
			}
			groups[gk] = st
			order = append(order, gk)
		}

		for i, spec := range a.aggs {
			if spec.Func == AggCount && (spec.Col == "*" || spec.Col == "") {
				st.counts[i]++
				continue
			}
			val, exists := r[spec.Col]
			if !exists || val == nil {
				continue
			}
			st.counts[i]++
			if f, ok := toFloat(val); ok {
				st.sums[i] += f
				st.numCounts[i]++
			}
			if !st.hasVal[i] {
				st.mins[i] = val
				st.maxs[i] = val
				st.hasVal[i] = true
			} else {
				if compareValues(val, st.mins[i]) < 0 {
					st.mins[i] = val
				}
				if compareValues(val, st.maxs[i]) > 0 {
					st.maxs[i] = val
				}
			}
		}
	}

	a.results = make([]Row, 0, len(order))
	for _, gk := range order {
		st := groups[gk]
		out := maps.Clone(st.groupVals)
		for i, spec := range a.aggs {
			switch spec.Func {
			case AggCount:
				out[spec.As] = st.counts[i]
			case AggSum:
				out[spec.As] = st.sums[i]
			case AggAvg:
				if st.numCounts[i] > 0 {
					out[spec.As] = st.sums[i] / float64(st.numCounts[i])
				} else {
					out[spec.As] = 0.0
				}
			case AggMin:
				out[spec.As] = st.mins[i]
			case AggMax:
				out[spec.As] = st.maxs[i]
			}
		}
		a.results = append(a.results, out)
	}
	a.idx = 0
	return nil
}

func (a *aggOp) Next() (Row, bool, error) {
	if a.idx >= len(a.results) {
		return nil, false, nil
	}
	r := a.results[a.idx]
	a.idx++
	return r, true, nil
}

func (a *aggOp) Close() error { return nil }

// ---------------------------------------------------------------------------
// TopK
// ---------------------------------------------------------------------------
type topKOp struct {
	child   Operator
	orderBy string
	desc    bool
	k       int
	results []Row
	idx     int
}

// NewTopK returns up to k rows ordered by orderBy.
func NewTopK(child Operator, orderBy string, desc bool, k int) Operator {
	return &topKOp{child: child, orderBy: orderBy, desc: desc, k: k}
}

func (t *topKOp) Open() error {
	rows, err := drainOp(t.child)
	if err != nil {
		return err
	}
	sort.SliceStable(rows, func(i, j int) bool {
		c := compareValues(rows[i][t.orderBy], rows[j][t.orderBy])
		if t.desc {
			return c > 0
		}
		return c < 0
	})
	if t.k <= 0 {
		t.results = nil
		t.idx = 0
		return nil
	}
	if t.k < len(rows) {
		rows = rows[:t.k]
	}
	t.results = rows
	t.idx = 0
	return nil
}

func (t *topKOp) Next() (Row, bool, error) {
	if t.idx >= len(t.results) {
		return nil, false, nil
	}
	r := t.results[t.idx]
	t.idx++
	return r, true, nil
}

func (t *topKOp) Close() error { return nil }

// ---------------------------------------------------------------------------
// Logical Plan Optimizer & Compiler
// ---------------------------------------------------------------------------
func planCols(n *PlanNode) map[string]bool {
	cols := make(map[string]bool)
	if n == nil {
		return cols
	}
	switch n.Kind {
	case PlanScan:
		for _, c := range n.Cols {
			cols[c] = true
		}
		for _, r := range n.Rows {
			for k := range r {
				cols[k] = true
			}
		}
	case PlanProject:
		for _, c := range n.Cols {
			cols[c] = true
		}
	case PlanFilter:
		return planCols(n.Left)
	case PlanJoin:
		for k := range planCols(n.Left) {
			cols[k] = true
		}
		for k := range planCols(n.Right) {
			cols[k] = true
		}
	}
	return cols
}

func subsetOf(req []string, available map[string]bool) bool {
	if len(req) == 0 {
		return false
	}
	for _, c := range req {
		if !available[c] {
			return false
		}
	}
	return true
}

func disjointFrom(req []string, cols map[string]bool) bool {
	for _, c := range req {
		if cols[c] {
			return false
		}
	}
	return true
}

func clonePlan(n *PlanNode) *PlanNode {
	if n == nil {
		return nil
	}
	cp := *n
	cp.Left = clonePlan(n.Left)
	cp.Right = clonePlan(n.Right)
	return &cp
}

// Optimize applies rule-based logical optimizations (predicate pushdown).
func Optimize(plan *PlanNode) *PlanNode {
	if plan == nil {
		return nil
	}
	n := clonePlan(plan)
	n.Left = Optimize(n.Left)
	n.Right = Optimize(n.Right)

	if n.Kind == PlanFilter && n.Left != nil {
		switch n.Left.Kind {
		case PlanProject:
			proj := n.Left
			if subsetOf(n.RequiredCols, planCols(proj.Left)) {
				pushedFilter := &PlanNode{
					Kind:         PlanFilter,
					Predicate:    n.Predicate,
					RequiredCols: n.RequiredCols,
					Left:         proj.Left,
				}
				return &PlanNode{
					Kind: PlanProject,
					Cols: proj.Cols,
					Left: Optimize(pushedFilter),
				}
			}
		case PlanJoin:
			join := n.Left
			leftCols := planCols(join.Left)
			rightCols := planCols(join.Right)
			// Respect right-wins mergeRows: push onto Left only when required cols are in Left AND not Right.
			if subsetOf(n.RequiredCols, leftCols) && disjointFrom(n.RequiredCols, rightCols) {
				join.Left = Optimize(&PlanNode{
					Kind:         PlanFilter,
					Predicate:    n.Predicate,
					RequiredCols: n.RequiredCols,
					Left:         join.Left,
				})
				return join
			}
			if subsetOf(n.RequiredCols, rightCols) {
				join.Right = Optimize(&PlanNode{
					Kind:         PlanFilter,
					Predicate:    n.Predicate,
					RequiredCols: n.RequiredCols,
					Left:         join.Right,
				})
				return join
			}
		}
	}
	return n
}

// Compile lowers a logical PlanNode tree into an executable Operator tree.
func Compile(plan *PlanNode) (Operator, error) {
	if plan == nil {
		return nil, errors.New("volcano: nil plan")
	}
	switch plan.Kind {
	case PlanScan:
		return NewSeqScan(plan.Rows, plan.ScanHook), nil
	case PlanFilter:
		child, err := Compile(plan.Left)
		if err != nil {
			return nil, err
		}
		return NewFilter(child, plan.Predicate), nil
	case PlanProject:
		child, err := Compile(plan.Left)
		if err != nil {
			return nil, err
		}
		return NewProject(child, plan.Cols), nil
	case PlanJoin:
		left, err := Compile(plan.Left)
		if err != nil {
			return nil, err
		}
		right, err := Compile(plan.Right)
		if err != nil {
			return nil, err
		}
		return NewHashJoin(left, right, plan.LeftKey, plan.RightKey), nil
	default:
		return nil, fmt.Errorf("volcano: unknown plan kind %q", plan.Kind)
	}
}

// Execute opens op, drains all rows, and closes op.
func Execute(op Operator) ([]Row, error) {
	return drainOp(op)
}
