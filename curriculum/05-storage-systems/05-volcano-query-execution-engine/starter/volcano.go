package volcano

import "errors"

var errNotImplemented = errors.New("TODO: not implemented")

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
	ScanHook     func(Row) // optional instrumentation callback on SeqScan
}

// NewSeqScan scans a slice of rows, invoking optional hooks on each yielded row.
func NewSeqScan(rows []Row, hooks ...func(Row)) Operator {
	return &unimplementedOp{}
}

// NewFilter yields rows from child satisfying pred.
func NewFilter(child Operator, pred func(Row) bool) Operator {
	return &unimplementedOp{}
}

// NewProject yields rows containing only cols.
func NewProject(child Operator, cols []string) Operator {
	return &unimplementedOp{}
}

// NewHashJoin performs an inner equi-join building a hash table on left.
func NewHashJoin(left, right Operator, leftKey, rightKey string) Operator {
	return &unimplementedOp{}
}

// NewSortMergeJoin performs an inner equi-join by sorting both sides.
func NewSortMergeJoin(left, right Operator, leftKey, rightKey string) Operator {
	return &unimplementedOp{}
}

// NewAggregate groups rows by groupBy columns and evaluates aggs.
// Output types: AggCount -> int, AggSum/AggAvg -> float64, AggMin/AggMax -> column value (or nil).
func NewAggregate(child Operator, groupBy []string, aggs []AggSpec) Operator {
	return &unimplementedOp{}
}

// NewTopK returns up to k rows ordered by orderBy.
func NewTopK(child Operator, orderBy string, desc bool, k int) Operator {
	return &unimplementedOp{}
}

// Optimize applies rule-based logical optimizations (predicate pushdown).
func Optimize(plan *PlanNode) *PlanNode {
	return plan
}

// Compile lowers a logical PlanNode tree into an executable Operator tree.
func Compile(plan *PlanNode) (Operator, error) {
	return nil, errNotImplemented
}

// Execute opens op, drains all rows, and closes op.
func Execute(op Operator) ([]Row, error) {
	return nil, errNotImplemented
}

type unimplementedOp struct{}

func (u *unimplementedOp) Open() error              { return errNotImplemented }
func (u *unimplementedOp) Next() (Row, bool, error) { return nil, false, errNotImplemented }
func (u *unimplementedOp) Close() error             { return nil }
