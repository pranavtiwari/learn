package obs

import (
	"encoding/hex"
	"errors"
	"fmt"
	"maps"
	"math"
	"math/rand"
	"slices"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
)

// Counter is a thread-safe monotonically increasing metric.
type Counter struct {
	mu  sync.Mutex
	val float64
}

func (c *Counter) Inc() {
	c.Add(1)
}

func (c *Counter) Add(delta float64) {
	if math.IsNaN(delta) || delta < 0 {
		return
	}
	c.mu.Lock()
	c.val += delta
	c.mu.Unlock()
}

func (c *Counter) Value() float64 {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.val
}

// Histogram tracks value distributions across sorted upper bounds and supports Merge.
type Histogram struct {
	mu      sync.Mutex
	bounds  []float64
	buckets []uint64 // len = len(bounds) + 1 (last slot is +Inf)
	count   uint64
	sum     float64
}

// NewHistogram initializes a Histogram with the given upper bucket bounds.
func NewHistogram(bounds []float64) *Histogram {
	b := make([]float64, 0, len(bounds))
	for _, v := range bounds {
		if !math.IsNaN(v) {
			b = append(b, v)
		}
	}
	slices.Sort(b)
	b = slices.Compact(b)
	return &Histogram{
		bounds:  b,
		buckets: make([]uint64, len(b)+1),
	}
}

func (h *Histogram) Observe(v float64) {
	if math.IsNaN(v) {
		return
	}
	h.mu.Lock()
	defer h.mu.Unlock()

	idx := sort.SearchFloat64s(h.bounds, v)
	h.buckets[idx]++
	h.count++
	h.sum += v
}

func (h *Histogram) Count() uint64 {
	h.mu.Lock()
	defer h.mu.Unlock()
	return h.count
}

func (h *Histogram) Sum() float64 {
	h.mu.Lock()
	defer h.mu.Unlock()
	return h.sum
}

func (h *Histogram) Quantile(q float64) float64 {
	h.mu.Lock()
	defer h.mu.Unlock()

	if h.count == 0 || len(h.bounds) == 0 || math.IsNaN(q) {
		return 0
	}
	if q <= 0 {
		return 0
	}
	if q > 1 {
		q = 1
	}

	target := q * float64(h.count)
	var cum uint64
	prevBound := 0.0
	for i, ub := range h.bounds {
		prevCount := cum
		cum += h.buckets[i]
		if float64(cum) >= target {
			if h.buckets[i] == 0 {
				return ub
			}
			frac := (target - float64(prevCount)) / float64(h.buckets[i])
			return prevBound + frac*(ub-prevBound)
		}
		prevBound = ub
	}
	return h.bounds[len(h.bounds)-1]
}

func (h *Histogram) Merge(other *Histogram) error {
	if other == nil || h == other {
		return nil
	}

	other.mu.Lock()
	otherBounds := slices.Clone(other.bounds)
	otherBuckets := slices.Clone(other.buckets)
	otherCount := other.count
	otherSum := other.sum
	other.mu.Unlock()

	h.mu.Lock()
	defer h.mu.Unlock()

	if !slices.Equal(h.bounds, otherBounds) {
		return errors.New("obs: cannot merge histograms with different bucket bounds")
	}
	for i := range h.buckets {
		h.buckets[i] += otherBuckets[i]
	}
	h.count += otherCount
	h.sum += otherSum
	return nil
}

// ---------------------------------------------------------------------------
// Metrics Registry & Prometheus Exposition
// ---------------------------------------------------------------------------
type metricEntry struct {
	name   string
	labels map[string]string
}

type Registry struct {
	mu          sync.Mutex
	counters    map[string]*Counter
	counterMeta map[string]metricEntry
	hists       map[string]*Histogram
	histMeta    map[string]metricEntry
}

func NewRegistry() *Registry {
	return &Registry{
		counters:    make(map[string]*Counter),
		counterMeta: make(map[string]metricEntry),
		hists:       make(map[string]*Histogram),
		histMeta:    make(map[string]metricEntry),
	}
}

var promLabelEscaper = strings.NewReplacer(`\`, `\\`, `"`, `\"`, "\n", `\n`)

func formatLabels(labels map[string]string) string {
	if len(labels) == 0 {
		return ""
	}
	keys := make([]string, 0, len(labels))
	for k := range labels {
		keys = append(keys, k)
	}
	slices.Sort(keys)
	parts := make([]string, 0, len(keys))
	for _, k := range keys {
		parts = append(parts, fmt.Sprintf(`%s="%s"`, k, promLabelEscaper.Replace(labels[k])))
	}
	return strings.Join(parts, ",")
}

func metricKey(name string, labels map[string]string) string {
	var sb strings.Builder
	sb.WriteString(strconv.Itoa(len(name)))
	sb.WriteByte(':')
	sb.WriteString(name)
	keys := make([]string, 0, len(labels))
	for k := range labels {
		keys = append(keys, k)
	}
	slices.Sort(keys)
	for _, k := range keys {
		v := labels[k]
		sb.WriteByte('|')
		sb.WriteString(strconv.Itoa(len(k)))
		sb.WriteByte(':')
		sb.WriteString(k)
		sb.WriteByte('=')
		sb.WriteString(strconv.Itoa(len(v)))
		sb.WriteByte(':')
		sb.WriteString(v)
	}
	return sb.String()
}

func (r *Registry) Counter(name string, labels map[string]string) *Counter {
	r.mu.Lock()
	defer r.mu.Unlock()
	k := metricKey(name, labels)
	if c, ok := r.counters[k]; ok {
		return c
	}
	c := &Counter{}
	r.counters[k] = c
	r.counterMeta[k] = metricEntry{name: name, labels: maps.Clone(labels)}
	return c
}

func (r *Registry) Histogram(name string, labels map[string]string, bounds []float64) *Histogram {
	r.mu.Lock()
	defer r.mu.Unlock()
	k := metricKey(name, labels)
	if h, ok := r.hists[k]; ok {
		return h
	}
	h := NewHistogram(bounds)
	r.hists[k] = h
	r.histMeta[k] = metricEntry{name: name, labels: maps.Clone(labels)}
	return h
}

func (r *Registry) ExposePrometheus() string {
	r.mu.Lock()
	defer r.mu.Unlock()

	var sb strings.Builder
	cKeys := make([]string, 0, len(r.counters))
	for k := range r.counters {
		cKeys = append(cKeys, k)
	}
	slices.Sort(cKeys)
	for _, k := range cKeys {
		meta := r.counterMeta[k]
		lbl := formatLabels(meta.labels)
		if lbl != "" {
			sb.WriteString(fmt.Sprintf("%s{%s} %g\n", meta.name, lbl, r.counters[k].Value()))
		} else {
			sb.WriteString(fmt.Sprintf("%s %g\n", meta.name, r.counters[k].Value()))
		}
	}

	hKeys := make([]string, 0, len(r.hists))
	for k := range r.hists {
		hKeys = append(hKeys, k)
	}
	slices.Sort(hKeys)
	for _, k := range hKeys {
		meta := r.histMeta[k]
		h := r.hists[k]
		baseLbl := formatLabels(meta.labels)

		h.mu.Lock()
		var cum uint64
		for i, ub := range h.bounds {
			cum += h.buckets[i]
			le := strconv.FormatFloat(ub, 'g', -1, 64)
			if baseLbl != "" {
				sb.WriteString(fmt.Sprintf(`%s_bucket{%s,le="%s"} %d`+"\n", meta.name, baseLbl, le, cum))
			} else {
				sb.WriteString(fmt.Sprintf(`%s_bucket{le="%s"} %d`+"\n", meta.name, le, cum))
			}
		}
		cum += h.buckets[len(h.bounds)]
		if baseLbl != "" {
			sb.WriteString(fmt.Sprintf(`%s_bucket{%s,le="+Inf"} %d`+"\n", meta.name, baseLbl, cum))
			sb.WriteString(fmt.Sprintf("%s_sum{%s} %g\n", meta.name, baseLbl, h.sum))
			sb.WriteString(fmt.Sprintf("%s_count{%s} %d\n", meta.name, baseLbl, h.count))
		} else {
			sb.WriteString(fmt.Sprintf(`%s_bucket{le="+Inf"} %d`+"\n", meta.name, cum))
			sb.WriteString(fmt.Sprintf("%s_sum %g\n", meta.name, h.sum))
			sb.WriteString(fmt.Sprintf("%s_count %d\n", meta.name, h.count))
		}
		h.mu.Unlock()
	}
	return sb.String()
}

// ---------------------------------------------------------------------------
// W3C Trace Context & Distributed Tracer
// ---------------------------------------------------------------------------
type TraceContext struct {
	TraceID string
	SpanID  string
	Sampled bool
}

func FormatTraceparent(tc TraceContext) string {
	flags := "00"
	if tc.Sampled {
		flags = "01"
	}
	return fmt.Sprintf("00-%s-%s-%s", tc.TraceID, tc.SpanID, flags)
}

func isLowerHex(s string) bool {
	for i := 0; i < len(s); i++ {
		c := s[i]
		if !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f')) {
			return false
		}
	}
	return true
}

func isAllZeroHex(s string) bool {
	for i := 0; i < len(s); i++ {
		if s[i] != '0' {
			return false
		}
	}
	return true
}

func ParseTraceparent(header string) (TraceContext, error) {
	parts := strings.Split(strings.TrimSpace(header), "-")
	if len(parts) != 4 {
		return TraceContext{}, errors.New("obs: invalid traceparent format")
	}
	ver, traceID, spanID, flagsStr := parts[0], parts[1], parts[2], parts[3]
	if ver != "00" {
		return TraceContext{}, errors.New("obs: invalid traceparent version")
	}
	if len(traceID) != 32 || !isLowerHex(traceID) || isAllZeroHex(traceID) {
		return TraceContext{}, errors.New("obs: invalid trace-id")
	}
	if len(spanID) != 16 || !isLowerHex(spanID) || isAllZeroHex(spanID) {
		return TraceContext{}, errors.New("obs: invalid span-id")
	}
	if len(flagsStr) != 2 || !isLowerHex(flagsStr) {
		return TraceContext{}, errors.New("obs: invalid flags")
	}
	fb, err := hex.DecodeString(flagsStr)
	if err != nil {
		return TraceContext{}, err
	}
	return TraceContext{
		TraceID: traceID,
		SpanID:  spanID,
		Sampled: (fb[0] & 0x01) == 1,
	}, nil
}

type Span struct {
	Name         string
	TraceID      string
	SpanID       string
	ParentSpanID string
	StartTime    time.Time
	EndTime      time.Time
	Attrs        map[string]string
}

type Tracer struct {
	mu    sync.Mutex
	rng   *rand.Rand
	spans map[string][]*Span
}

func NewTracer(rng *rand.Rand) *Tracer {
	if rng == nil {
		rng = rand.New(rand.NewSource(42))
	}
	return &Tracer{
		rng:   rng,
		spans: make(map[string][]*Span),
	}
}

func (t *Tracer) randomHex(numBytes int) string {
	b := make([]byte, numBytes)
	t.rng.Read(b)
	// Ensure non-zero
	b[0] |= 0x01
	return hex.EncodeToString(b)
}

func (t *Tracer) StartSpan(name string, parent *TraceContext) *Span {
	t.mu.Lock()
	defer t.mu.Unlock()

	var traceID, parentID string
	if parent != nil && parent.TraceID != "" {
		traceID = parent.TraceID
		parentID = parent.SpanID
	} else {
		traceID = t.randomHex(16)
	}
	spanID := t.randomHex(8)

	s := &Span{
		Name:         name,
		TraceID:      traceID,
		SpanID:       spanID,
		ParentSpanID: parentID,
		StartTime:    time.Now(),
		Attrs:        make(map[string]string),
	}
	t.spans[traceID] = append(t.spans[traceID], s)
	return s
}

func (t *Tracer) FinishSpan(s *Span) {
	if s == nil {
		return
	}
	t.mu.Lock()
	s.EndTime = time.Now()
	t.mu.Unlock()
}

func (t *Tracer) TraceTree(traceID string) []*Span {
	t.mu.Lock()
	defer t.mu.Unlock()
	src := t.spans[traceID]
	list := make([]*Span, len(src))
	for i, sp := range src {
		cp := *sp
		cp.Attrs = maps.Clone(sp.Attrs)
		list[i] = &cp
	}
	sort.SliceStable(list, func(i, j int) bool {
		return list[i].StartTime.Before(list[j].StartTime)
	})
	return list
}

// ---------------------------------------------------------------------------
// Multi-Window SLO Burn-Rate Alerting
// ---------------------------------------------------------------------------
func EvaluateBurnRate(sloTarget, shortErrRate, longErrRate, burnThreshold float64) bool {
	budget := 1.0 - sloTarget
	if budget <= 0 || burnThreshold <= 0 {
		return false
	}
	const eps = 1e-12
	thresholdRate := burnThreshold * budget
	return shortErrRate+eps >= thresholdRate && longErrRate+eps >= thresholdRate
}
