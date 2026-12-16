package obs

import (
	"errors"
	"math/rand"
	"time"
)

var errNotImplemented = errors.New("TODO: not implemented")

// Counter is a thread-safe monotonically increasing metric.
type Counter struct{}

func (c *Counter) Inc()               {}
func (c *Counter) Add(delta float64)  {}
func (c *Counter) Value() float64     { return 0 }

// Histogram tracks value distributions across sorted upper bounds and supports Merge.
type Histogram struct{}

// NewHistogram initializes a Histogram with the given upper bucket bounds.
func NewHistogram(bounds []float64) *Histogram {
	return &Histogram{}
}

func (h *Histogram) Observe(v float64)        {}
func (h *Histogram) Count() uint64            { return 0 }
func (h *Histogram) Sum() float64             { return 0 }
func (h *Histogram) Quantile(q float64) float64 { return 0 }
func (h *Histogram) Merge(other *Histogram) error {
	return errNotImplemented
}

// Registry holds named metrics and exports Prometheus text exposition format.
type Registry struct{}

func NewRegistry() *Registry {
	return &Registry{}
}

func (r *Registry) Counter(name string, labels map[string]string) *Counter {
	return &Counter{}
}

func (r *Registry) Histogram(name string, labels map[string]string, bounds []float64) *Histogram {
	return &Histogram{}
}

func (r *Registry) ExposePrometheus() string {
	return ""
}

// TraceContext holds W3C Trace Context identifiers.
type TraceContext struct {
	TraceID string // 32 lowercase hex chars
	SpanID  string // 16 lowercase hex chars
	Sampled bool
}

// FormatTraceparent encodes TraceContext as a W3C traceparent header.
func FormatTraceparent(tc TraceContext) string {
	return ""
}

// ParseTraceparent parses and validates a W3C traceparent header.
func ParseTraceparent(header string) (TraceContext, error) {
	return TraceContext{}, errNotImplemented
}

// Span represents a single timed operation inside a distributed trace.
type Span struct {
	Name         string
	TraceID      string
	SpanID       string
	ParentSpanID string
	StartTime    time.Time
	EndTime      time.Time
	Attrs        map[string]string
}

// Tracer starts, records, and queries spans.
type Tracer struct{}

func NewTracer(rng *rand.Rand) *Tracer {
	return &Tracer{}
}

func (t *Tracer) StartSpan(name string, parent *TraceContext) *Span {
	return &Span{Name: name}
}

func (t *Tracer) FinishSpan(s *Span) {}

func (t *Tracer) TraceTree(traceID string) []*Span {
	return nil
}

// EvaluateBurnRate returns true only when BOTH short and long windows meet or exceed burnThreshold * errorBudget.
func EvaluateBurnRate(sloTarget, shortErrRate, longErrRate, burnThreshold float64) bool {
	return false
}
