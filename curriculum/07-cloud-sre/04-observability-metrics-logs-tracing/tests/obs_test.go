package obs

import (
	"math"
	"math/rand"
	"strings"
	"sync"
	"testing"
)

func TestHistogramQuantilesMergeAndPrometheusExposition(t *testing.T) {
	reg := NewRegistry()
	c := reg.Counter("http_requests_total", map[string]string{"service": "api", "status": "200"})
	c.Inc()
	c.Add(4)
	c.Add(math.NaN())
	c.Add(-3)
	if c.Value() != 5 {
		t.Fatalf("expected counter to ignore NaN and negative delta, got %v", c.Value())
	}

	h1 := reg.Histogram("http_latency_ms", map[string]string{"service": "api"}, []float64{10, 50, 50, 100, 500})
	h1.Observe(math.NaN())
	for i := 0; i < 50; i++ {
		h1.Observe(5) // <= 10
	}
	for i := 0; i < 40; i++ {
		h1.Observe(40) // <= 50
	}
	for i := 0; i < 10; i++ {
		h1.Observe(200) // <= 500
	}

	p50 := h1.Quantile(0.50)
	p95 := h1.Quantile(0.95)
	if math.Abs(p50-10.0) > 1.0 {
		t.Fatalf("expected p50 ~10ms, got %.2f", p50)
	}
	if p95 < 100.0 || p95 > 500.0 {
		t.Fatalf("expected p95 in [100, 500], got %.2f", p95)
	}

	// Quantile(1.0) must walk buckets rather than jumping to bounds[len-1].
	hEarly := NewHistogram([]float64{10, 50, 100, 500})
	hEarly.Observe(5)
	hEarly.Observe(8)
	if q1 := hEarly.Quantile(1.0); math.Abs(q1-10.0) > 1e-6 {
		t.Fatalf("expected Quantile(1.0) = 10 when all samples <= 10, got %.2f", q1)
	}

	// Merge second pod's histogram
	h2 := NewHistogram([]float64{10, 50, 100, 500})
	for i := 0; i < 100; i++ {
		h2.Observe(8)
	}
	if err := h1.Merge(h2); err != nil {
		t.Fatalf("Merge failed: %v", err)
	}
	if h1.Count() != 200 {
		t.Fatalf("expected merged count 200, got %d", h1.Count())
	}
	// Self-merge must not deadlock.
	if err := h1.Merge(h1); err != nil {
		t.Fatalf("self Merge failed: %v", err)
	}

	// Prometheus label escaping and collision prevention.
	cEsc := reg.Counter("escaped_metric", map[string]string{"msg": "a\"b\\c\nd"})
	cEsc.Inc()
	c1 := reg.Counter("collide_test", map[string]string{"a": `1,b="2"`})
	c1.Add(1)
	c2 := reg.Counter("collide_test", map[string]string{"a": "1", "b": "2"})
	c2.Add(2)
	if c1 == c2 || c1.Value() != 1 || c2.Value() != 2 {
		t.Fatalf("metricKey collision between distinct label maps: c1=%v c2=%v", c1.Value(), c2.Value())
	}

	prom := reg.ExposePrometheus()
	for _, want := range []string{
		`http_requests_total{service="api",status="200"} 5`,
		`http_latency_ms_bucket{service="api",le="10"} 150`,
		`http_latency_ms_bucket{service="api",le="+Inf"} 200`,
		`http_latency_ms_count{service="api"} 200`,
		`escaped_metric{msg="a\"b\\c\nd"} 1`,
	} {
		if !strings.Contains(prom, want) {
			t.Fatalf("Prometheus output missing %q:\n%s", want, prom)
		}
	}
}

func TestConcurrentMergeAndTracerUnderRace(t *testing.T) {
	h1 := NewHistogram([]float64{10, 50, 100})
	h2 := NewHistogram([]float64{10, 50, 100})
	h1.Observe(5)
	h2.Observe(20)

	var wg sync.WaitGroup
	for i := 0; i < 8; i++ {
		wg.Add(2)
		go func() {
			defer wg.Done()
			for j := 0; j < 20; j++ {
				h1.Observe(15)
				_ = h1.Merge(h2)
			}
		}()
		go func() {
			defer wg.Done()
			for j := 0; j < 20; j++ {
				h2.Observe(25)
				_ = h2.Merge(h1)
			}
		}()
	}
	wg.Wait()

	tr := NewTracer(rand.New(rand.NewSource(7)))
	root := tr.StartSpan("root", nil)
	ctx := TraceContext{TraceID: root.TraceID, SpanID: root.SpanID, Sampled: true}
	var twg sync.WaitGroup
	for i := 0; i < 8; i++ {
		twg.Add(1)
		go func() {
			defer twg.Done()
			for j := 0; j < 10; j++ {
				sp := tr.StartSpan("worker", &ctx)
				tr.FinishSpan(sp)
				_ = tr.TraceTree(root.TraceID)
			}
		}()
	}
	twg.Wait()
	tr.FinishSpan(root)
	if got := tr.TraceTree(root.TraceID); len(got) != 81 {
		t.Fatalf("expected 81 spans in TraceTree, got %d", len(got))
	}
}

func TestW3CTraceContextAndTracerTree(t *testing.T) {
	tr := NewTracer(rand.New(rand.NewSource(42)))
	root := tr.StartSpan("gateway.handle", nil)

	wireHeader := FormatTraceparent(TraceContext{
		TraceID: root.TraceID,
		SpanID:  root.SpanID,
		Sampled: true,
	})
	parsed, err := ParseTraceparent(wireHeader)
	if err != nil {
		t.Fatalf("ParseTraceparent failed: %v", err)
	}
	if parsed.TraceID != root.TraceID || parsed.SpanID != root.SpanID || !parsed.Sampled {
		t.Fatalf("parsed TraceContext mismatch: %+v", parsed)
	}

	child := tr.StartSpan("db.query", &parsed)
	tr.FinishSpan(child)
	tr.FinishSpan(root)

	if child.TraceID != root.TraceID || child.ParentSpanID != root.SpanID || child.SpanID == root.SpanID {
		t.Fatalf("invalid child span linkage: root=%+v child=%+v", root, child)
	}

	tree := tr.TraceTree(root.TraceID)
	if len(tree) != 2 || tree[0].Name != "gateway.handle" || tree[1].Name != "db.query" {
		t.Fatalf("unexpected TraceTree: %+v", tree)
	}

	// Valid unsampled traceparent
	unsampled, err := ParseTraceparent("00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-00")
	if err != nil || unsampled.Sampled {
		t.Fatalf("expected valid unsampled traceparent, got %+v (%v)", unsampled, err)
	}

	// Reject malformed headers, non-"00" version, and uppercase hex
	for _, bad := range []string{
		"not-a-header",
		"00-00000000000000000000000000000000-00f067aa0ba902b7-01",
		"00-4bf92f3577b34da6a3ce929d0e0e4736-0000000000000000-01",
		"ff-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
		"01-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
		"00-4BF92F3577B34DA6A3CE929D0E0E4736-00f067aa0ba902b7-01",
		"00-4bf92f3577b34da6a3ce929d0e0e4736-00F067AA0BA902B7-01",
		"00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-0A",
	} {
		if _, err := ParseTraceparent(bad); err == nil {
			t.Fatalf("expected error for invalid traceparent %q", bad)
		}
	}
}

func TestSLOBurnRateMultiWindow(t *testing.T) {
	// 99.9% SLO -> error budget = 0.001. Threshold = 14.4x -> errRate >= 0.0144
	// 0. Exact boundary with IEEE-754 float safety!
	if !EvaluateBurnRate(0.999, 0.0144, 0.0144, 14.4) {
		t.Fatal("expected burn-rate alert to fire at exact 14.4x boundary (0.0144)")
	}
	// 1. Both short & long windows burning fast -> PAGE!
	if !EvaluateBurnRate(0.999, 0.02, 0.015, 14.4) {
		t.Fatal("expected burn-rate alert to fire when both windows exceed 14.4x")
	}
	// 2. Brief spike already recovered (short window clean) -> DO NOT PAGE
	if EvaluateBurnRate(0.999, 0.001, 0.02, 14.4) {
		t.Fatal("expected no alert when short window recovered")
	}
	// 3. Tiny short blip not yet affecting long window -> DO NOT PAGE
	if EvaluateBurnRate(0.999, 0.02, 0.005, 14.4) {
		t.Fatal("expected no alert when long window is below threshold")
	}
}
