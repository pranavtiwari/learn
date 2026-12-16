package lb

import (
	"errors"
	"io"
	"math/rand"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

type roundTripFunc func(*http.Request) (*http.Response, error)

func (f roundTripFunc) RoundTrip(r *http.Request) (*http.Response, error) {
	return f(r)
}

func makeResponse(status int, body string, hdrs map[string]string) *http.Response {
	h := make(http.Header)
	for k, v := range hdrs {
		h.Set(k, v)
	}
	return &http.Response{
		StatusCode: status,
		Header:     h,
		Body:       io.NopCloser(strings.NewReader(body)),
	}
}

func TestTokenBucketLimiterDeterministicAndAllowN(t *testing.T) {
	now := time.Unix(1000, 0)
	lim := NewTokenBucketLimiter(5.0, 3.0, func() time.Time { return now })

	for i := 0; i < 3; i++ {
		if !lim.Allow("tenant-a") {
			t.Fatalf("expected token %d to be allowed", i)
		}
	}
	if lim.Allow("tenant-a") {
		t.Fatal("expected 4th burst call to be rate limited")
	}

	if !lim.Allow("tenant-b") {
		t.Fatal("expected tenant-b to have independent bucket")
	}

	now = now.Add(400 * time.Millisecond)
	if !lim.Allow("tenant-a") || !lim.Allow("tenant-a") {
		t.Fatal("expected 2 refilled tokens for tenant-a")
	}
	if lim.Allow("tenant-a") {
		t.Fatal("expected bucket to be empty again")
	}

	if !lim.AllowN("tenant-c", 2.5) {
		t.Fatal("expected AllowN(2.5) to succeed against burst 3.0")
	}
	if lim.AllowN("tenant-c", 1.0) {
		t.Fatal("expected AllowN(1.0) to fail with 0.5 tokens left")
	}
	if lim.AllowN("tenant-c", -1.0) {
		t.Fatal("expected negative AllowN to be rejected")
	}
	now = now.Add(200 * time.Millisecond) // +1.0 token -> 1.5 tokens
	if !lim.AllowN("tenant-c", 1.5) {
		t.Fatal("expected AllowN(1.5) to succeed after refill")
	}
}

func TestProxyHeadersHealthChecksPathPrefixAnd503(t *testing.T) {
	var b1Up atomic.Bool
	b1Up.Store(true)
	var b2Up atomic.Bool
	b2Up.Store(false)

	var seenConn, seenSecretHop, seenTrailer, seenXFF, seenXFH, seenPath string

	lb := NewLoadBalancer([]BackendConfig{
		{
			ID:          "b1",
			URL:         "http://b1.internal/v1",
			HealthCheck: func() bool { return b1Up.Load() },
			Transport: roundTripFunc(func(r *http.Request) (*http.Response, error) {
				seenConn = r.Header.Get("Connection")
				seenSecretHop = r.Header.Get("X-Hop-Secret")
				seenTrailer = r.Header.Get("Trailer")
				seenXFF = r.Header.Get("X-Forwarded-For")
				seenXFH = r.Header.Get("X-Forwarded-Host")
				seenPath = r.URL.Path
				return makeResponse(200, "from-b1", map[string]string{
					"Keep-Alive": "timeout=5",
					"Trailer":    "X-Checksum",
					"X-Backend":  "b1",
				}), nil
			}),
		},
		{
			ID:          "b2",
			URL:         "http://b2.internal/v1",
			HealthCheck: func() bool { return b2Up.Load() },
			Transport: roundTripFunc(func(r *http.Request) (*http.Response, error) {
				return makeResponse(200, "from-b2", nil), nil
			}),
		},
	}, NewTokenBucketLimiter(100, 10, nil), rand.New(rand.NewSource(1)))

	lb.RunHealthChecks()

	req := httptest.NewRequest("GET", "http://api.example.com/orders", nil)
	req.RemoteAddr = "203.0.113.9:4321"
	req.Header.Add("Connection", "X-Hop-Secret")
	req.Header.Add("Connection", "X-Other-Hop")
	req.Header.Set("X-Hop-Secret", "drop-me")
	req.Header.Set("X-Other-Hop", "drop-me-too")
	req.Header.Set("Trailer", "X-Req-Sig")
	req.Header.Add("X-Forwarded-For", "198.51.100.1")
	req.Header.Add("X-Forwarded-For", "198.51.100.2")
	req.Header.Set("X-Tenant-ID", "t1")

	rec := httptest.NewRecorder()
	lb.ServeHTTP(rec, req)

	if rec.Code != 200 || rec.Body.String() != "from-b1" {
		t.Fatalf("unexpected response: %d %q", rec.Code, rec.Body.String())
	}
	if seenConn != "" || seenSecretHop != "" || seenTrailer != "" {
		t.Fatalf("hop-by-hop headers were not stripped: Connection=%q X-Hop-Secret=%q Trailer=%q", seenConn, seenSecretHop, seenTrailer)
	}
	if seenPath != "/v1/orders" {
		t.Fatalf("expected prefix-joined path /v1/orders, got %q", seenPath)
	}
	if seenXFF != "198.51.100.1, 198.51.100.2, 203.0.113.9" || seenXFH != "api.example.com" {
		t.Fatalf("unexpected forwarding headers: XFF=%q XFH=%q", seenXFF, seenXFH)
	}
	if rec.Header().Get("Keep-Alive") != "" || rec.Header().Get("Trailer") != "" || rec.Header().Get("X-Backend") != "b1" {
		t.Fatalf("unexpected response headers: %+v", rec.Header())
	}

	b1Up.Store(false)
	lb.RunHealthChecks()
	rec503 := httptest.NewRecorder()
	lb.ServeHTTP(rec503, httptest.NewRequest("GET", "http://api.example.com/", nil))
	if rec503.Code != 503 {
		t.Fatalf("expected 503 when all backends down, got %d", rec503.Code)
	}
}

func TestP2CSteersAwayFromSlowAndBusyBackendsAndRateLimits429(t *testing.T) {
	var fastHits, slowHits, b3Hits atomic.Int64

	lb := NewLoadBalancer([]BackendConfig{
		{
			ID:  "fast-1",
			URL: "http://fast1.internal",
			Transport: roundTripFunc(func(r *http.Request) (*http.Response, error) {
				fastHits.Add(1)
				return makeResponse(200, "fast1", nil), nil
			}),
		},
		{
			ID:  "fast-2",
			URL: "http://fast2.internal",
			Transport: roundTripFunc(func(r *http.Request) (*http.Response, error) {
				b3Hits.Add(1)
				return makeResponse(200, "fast2", nil), nil
			}),
		},
		{
			ID:  "slow",
			URL: "http://slow.internal",
			Transport: roundTripFunc(func(r *http.Request) (*http.Response, error) {
				slowHits.Add(1)
				time.Sleep(2 * time.Millisecond)
				return makeResponse(200, "slow", nil), nil
			}),
		},
	}, NewTokenBucketLimiter(1000, 100, nil), rand.New(rand.NewSource(7)))

	for i := 0; i < 45; i++ {
		req := httptest.NewRequest("GET", "http://gw/work", nil)
		req.Header.Set("X-Tenant-ID", "bench")
		rec := httptest.NewRecorder()
		lb.ServeHTTP(rec, req)
		if rec.Code != 200 {
			t.Fatalf("unexpected status %d", rec.Code)
		}
	}
	totalFast := fastHits.Load() + b3Hits.Load()
	if totalFast <= slowHits.Load()*3 {
		t.Fatalf("expected P2C+EWMA over 3 backends to steer away from slow backend: fast1=%d fast2=%d slow=%d",
			fastHits.Load(), b3Hits.Load(), slowHits.Load())
	}

	now := time.Unix(500, 0)
	strictLB := NewLoadBalancer([]BackendConfig{
		{
			ID:        "fast",
			URL:       "http://fast.internal",
			Transport: roundTripFunc(func(r *http.Request) (*http.Response, error) { return makeResponse(200, "ok", nil), nil }),
		},
	}, NewTokenBucketLimiter(1, 2, func() time.Time { return now }), nil)

	for i := 0; i < 3; i++ {
		req := httptest.NewRequest("GET", "http://gw/", nil)
		req.Header.Set("X-Tenant-ID", "bursty")
		rec := httptest.NewRecorder()
		strictLB.ServeHTTP(rec, req)
		if i < 2 && rec.Code != 200 {
			t.Fatalf("expected 200 on request %d, got %d", i, rec.Code)
		}
		if i == 2 && rec.Code != 429 {
			t.Fatalf("expected 429 on 3rd request, got %d", rec.Code)
		}
	}
}

func TestP2CConcurrentActiveConnsUnderRace(t *testing.T) {
	entered := make(chan struct{})
	release := make(chan struct{})
	var releaseOnce sync.Once
	defer releaseOnce.Do(func() { close(release) })

	var busyInFlight, fastHits, busyHits atomic.Int64
	lb := NewLoadBalancer([]BackendConfig{
		{
			ID:  "busy",
			URL: "http://busy.internal",
			Transport: roundTripFunc(func(r *http.Request) (*http.Response, error) {
				busyHits.Add(1)
				if r.Header.Get("X-Hold") == "1" {
					busyInFlight.Add(1)
					select {
					case entered <- struct{}{}:
					default:
					}
					<-release
					busyInFlight.Add(-1)
				}
				return makeResponse(200, "busy", nil), nil
			}),
		},
		{
			ID:  "idle-1",
			URL: "http://idle1.internal",
			Transport: roundTripFunc(func(r *http.Request) (*http.Response, error) {
				fastHits.Add(1)
				return makeResponse(200, "idle1", nil), nil
			}),
		},
		{
			ID:  "idle-2",
			URL: "http://idle2.internal",
			Transport: roundTripFunc(func(r *http.Request) (*http.Response, error) {
				fastHits.Add(1)
				return makeResponse(200, "idle2", nil), nil
			}),
		},
	}, NewTokenBucketLimiter(10000, 1000, nil), rand.New(rand.NewSource(11)))

	var holdWG sync.WaitGroup
	for i := 0; i < 6; i++ {
		holdWG.Add(1)
		go func() {
			defer holdWG.Done()
			req := httptest.NewRequest("GET", "http://gw/hold", nil)
			req.Header.Set("X-Hold", "1")
			req.Header.Set("X-Tenant-ID", "holder")
			rec := httptest.NewRecorder()
			lb.ServeHTTP(rec, req)
		}()
	}

	// Wait until at least one request is blocked in flight on busy or fast.
	select {
	case <-entered:
	case <-time.After(1 * time.Second):
	}

	var workerWG sync.WaitGroup
	for g := 0; g < 8; g++ {
		workerWG.Add(1)
		go func() {
			defer workerWG.Done()
			for j := 0; j < 10; j++ {
				req := httptest.NewRequest("GET", "http://gw/fast", nil)
				req.Header.Set("X-Tenant-ID", "worker")
				rec := httptest.NewRecorder()
				lb.ServeHTTP(rec, req)
				if rec.Code != 200 {
					t.Errorf("unexpected code %d", rec.Code)
				}
			}
		}()
	}
	workerWG.Wait()
	releaseOnce.Do(func() { close(release) })
	holdWG.Wait()

	if fastHits.Load() == 0 {
		t.Fatal("expected concurrent requests to hit idle backends")
	}
}

func TestTransportError502AndTransientErrorRecovery(t *testing.T) {
	var failFirst atomic.Bool
	failFirst.Store(true)
	var b1Hits, b2Hits atomic.Int64

	lb := NewLoadBalancer([]BackendConfig{
		{
			ID:  "b1",
			URL: "http://b1.internal",
			Transport: roundTripFunc(func(r *http.Request) (*http.Response, error) {
				b1Hits.Add(1)
				if failFirst.Load() {
					return nil, errors.New("dial tcp: connection refused")
				}
				return makeResponse(200, "b1-ok", nil), nil
			}),
		},
		{
			ID:  "b2",
			URL: "http://b2.internal",
			Transport: roundTripFunc(func(r *http.Request) (*http.Response, error) {
				b2Hits.Add(1)
				return makeResponse(200, "b2-ok", nil), nil
			}),
		},
	}, NewTokenBucketLimiter(10000, 1000, nil), rand.New(rand.NewSource(3)))

	// Trigger a 502 on b1.
	saw502 := false
	for i := 0; i < 10 && !saw502; i++ {
		rec := httptest.NewRecorder()
		lb.ServeHTTP(rec, httptest.NewRequest("GET", "http://gw/err", nil))
		if rec.Code == http.StatusBadGateway {
			saw502 = true
		}
	}
	if !saw502 {
		t.Fatal("expected 502 Bad Gateway on upstream transport error")
	}

	// Clear transient error and verify b1 is not permanently starved after decay.
	failFirst.Store(false)
	b1Before := b1Hits.Load()
	deadline := time.Now().Add(1500 * time.Millisecond)
	recovered := false
	for time.Now().Before(deadline) {
		for i := 0; i < 6; i++ {
			rec := httptest.NewRecorder()
			lb.ServeHTTP(rec, httptest.NewRequest("GET", "http://gw/ok", nil))
			if rec.Code != 200 {
				t.Fatalf("expected 200 after transient error cleared, got %d", rec.Code)
			}
		}
		if b1Hits.Load() > b1Before {
			recovered = true
			break
		}
		time.Sleep(50 * time.Millisecond)
	}
	if !recovered {
		t.Fatalf("expected b1 to recover in 2-node pool after transient error decayed (b1=%d b2=%d)", b1Hits.Load(), b2Hits.Load())
	}
}
