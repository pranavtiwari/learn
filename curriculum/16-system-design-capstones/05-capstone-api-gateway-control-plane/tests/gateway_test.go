package gateway

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

const testSecret = "s3cr3t-admin-token"

type fakeClock struct {
	mu sync.Mutex
	t  time.Time
}

func (f *fakeClock) Now() time.Time {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.t
}

func (f *fakeClock) Advance(d time.Duration) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.t = f.t.Add(d)
}

func baseConfig(version uint64, upstream string) Config {
	return Config{
		Version: version,
		Routes: []Route{
			{ID: "api", PathPrefix: "/api/", Upstream: upstream, StripPrefix: false},
		},
		Tenants: []Tenant{
			{ID: "alice", APIKey: "alice-key", RatePerSec: 1000, Burst: 1000, Priority: 1},
			{ID: "bob", APIKey: "bob-key", RatePerSec: 1000, Burst: 1000},
		},
	}
}

func newGatewayForTest(t *testing.T, cfg Config) (*Gateway, *ControlPlane, *fakeClock) {
	t.Helper()
	cp, err := NewControlPlane(cfg)
	if err != nil {
		t.Fatalf("NewControlPlane: %v", err)
	}
	gw := NewGateway(cp, testSecret)
	fc := &fakeClock{t: time.Unix(1_700_000_000, 0)}
	gw.SetClock(fc.Now)
	return gw, cp, fc
}

func doReq(t *testing.T, url, method string, headers map[string]string) *http.Response {
	t.Helper()
	req, _ := http.NewRequest(method, url, nil)
	for k, v := range headers {
		req.Header.Set(k, v)
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatalf("%s %s: %v", method, url, err)
	}
	return resp
}

func bodyString(t *testing.T, resp *http.Response) string {
	t.Helper()
	defer resp.Body.Close()
	b, _ := io.ReadAll(resp.Body)
	return string(b)
}

func TestControlPlaneValidateAndStale(t *testing.T) {
	up := "http://127.0.0.1:9000"
	if err := ValidateConfig(baseConfig(1, up)); err != nil {
		t.Fatalf("valid config rejected: %v", err)
	}
	bad := baseConfig(1, "not-a-url")
	if err := ValidateConfig(bad); err == nil {
		t.Fatal("bad upstream accepted")
	}
	dup := baseConfig(1, up)
	dup.Routes = append(dup.Routes, dup.Routes[0])
	dup.Routes[1].ID = "other"
	if err := ValidateConfig(dup); err == nil {
		t.Fatal("duplicate prefix accepted")
	}
	cp, err := NewControlPlane(baseConfig(5, up))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := cp.Update(baseConfig(5, up)); !errors.Is(err, ErrStaleConfig) {
		t.Fatalf("same-version update err = %v, want ErrStaleConfig", err)
	}
	if _, err := cp.Update(baseConfig(3, up)); !errors.Is(err, ErrStaleConfig) {
		t.Fatalf("older-version update err = %v", err)
	}
	snap, err := cp.Update(baseConfig(6, up))
	if err != nil || snap.Version != 6 {
		t.Fatalf("Update = %+v, %v", snap, err)
	}
	// Mutating a returned snapshot must not affect published state.
	snap.Config.Routes[0].Upstream = "http://evil.invalid"
	if got := cp.Snapshot().Config.Routes[0].Upstream; got == "http://evil.invalid" {
		t.Fatal("snapshot mutation leaked into control plane")
	}
	// Lease pinning: acquire, update, lease still sees old version.
	lease := cp.Acquire()
	if _, err := cp.Update(baseConfig(7, up)); err != nil {
		t.Fatal(err)
	}
	if lease.Snapshot().Version != 6 {
		t.Fatalf("lease sees version %d, want pinned 6", lease.Snapshot().Version)
	}
	lease.Release()
	if cp.Snapshot().Version != 7 {
		t.Fatal("current version not 7")
	}
}

func TestTokenIssueVerify(t *testing.T) {
	now := time.Unix(1_700_000_000, 0)
	tok := IssueToken(testSecret, "alice", now.Add(time.Hour))
	id, err := VerifyToken(testSecret, tok, now)
	if err != nil || id != "alice" {
		t.Fatalf("Verify = %q, %v", id, err)
	}
	if _, err := VerifyToken(testSecret, tok, now.Add(2*time.Hour)); !errors.Is(err, ErrUnauthorized) {
		t.Fatalf("expired token err = %v", err)
	}
	tampered := tok[:len(tok)-1] + "0"
	if tok[len(tok)-1] == '0' {
		tampered = tok[:len(tok)-1] + "1"
	}
	if _, err := VerifyToken(testSecret, tampered, now); !errors.Is(err, ErrUnauthorized) {
		t.Fatalf("tampered token err = %v", err)
	}
	if _, err := VerifyToken("wrong-secret", tok, now); !errors.Is(err, ErrUnauthorized) {
		t.Fatalf("wrong-secret err = %v", err)
	}
}

func echoUpstream(body string) *httptest.Server {
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintf(w, "%s tenant=%s trace=%s path=%s", body, r.Header.Get(TenantHeader), r.Header.Get(TraceParent), r.URL.Path)
	}))
}

func TestRoutingAuthAndTrace(t *testing.T) {
	up := echoUpstream("upstream-ok")
	defer up.Close()
	cfg := baseConfig(1, up.URL)
	cfg.Routes = append(cfg.Routes, Route{ID: "api-admin", PathPrefix: "/api/admin/", Upstream: up.URL})
	gw, cp, _ := newGatewayForTest(t, cfg)
	srv := httptest.NewServer(gw)
	defer srv.Close()

	// 404 for unknown route.
	resp := doReq(t, srv.URL+"/nope", "GET", map[string]string{APIKeyHeader: "alice-key"})
	if resp.StatusCode != 404 {
		t.Fatalf("unknown route = %d, want 404", resp.StatusCode)
	}
	_ = bodyString(t, resp)
	// 401 without/with wrong key.
	resp = doReq(t, srv.URL+"/api/x", "GET", nil)
	if resp.StatusCode != 401 {
		t.Fatalf("no auth = %d, want 401", resp.StatusCode)
	}
	_ = bodyString(t, resp)
	resp = doReq(t, srv.URL+"/api/x", "GET", map[string]string{APIKeyHeader: "wrong"})
	if resp.StatusCode != 401 {
		t.Fatalf("wrong key = %d, want 401", resp.StatusCode)
	}
	_ = bodyString(t, resp)
	// Happy path with API key, trace propagation, tenant header.
	resp = doReq(t, srv.URL+"/api/hello", "GET", map[string]string{
		APIKeyHeader: "alice-key", TraceParent: "trace-abc",
	})
	body := bodyString(t, resp)
	if resp.StatusCode != 200 || !strings.Contains(body, "tenant=alice") || !strings.Contains(body, "trace=trace-abc") {
		t.Fatalf("happy path = %d %q", resp.StatusCode, body)
	}
	// Bearer token auth.
	now := time.Unix(1_700_000_000, 0)
	tok := IssueToken(testSecret, "bob", now.Add(time.Hour))
	resp = doReq(t, srv.URL+"/api/hello", "GET", map[string]string{"Authorization": "Bearer " + tok})
	body = bodyString(t, resp)
	if resp.StatusCode != 200 || !strings.Contains(body, "tenant=bob") {
		t.Fatalf("bearer path = %d %q", resp.StatusCode, body)
	}
	// 405 when method not allowed.
	cfg2 := baseConfig(2, up.URL)
	cfg2.Routes[0].Methods = []string{"POST"}
	// (same gateway still on v1; use control plane update via cp)
	if _, err := cp.Update(cfg2); err != nil {
		t.Fatal(err)
	}
	resp = doReq(t, srv.URL+"/api/hello", "GET", map[string]string{APIKeyHeader: "alice-key"})
	if resp.StatusCode != 405 {
		t.Fatalf("GET on POST-only route = %d, want 405", resp.StatusCode)
	}
	_ = bodyString(t, resp)

	// Metrics + access log recorded.
	m := gw.Metrics()["api"]
	if m.Requests == 0 || len(m.Buckets) != len(HistogramBoundsMs)+1 {
		t.Fatalf("metrics = %+v", m)
	}
	logs := gw.AccessLogs()
	foundTrace := false
	for _, l := range logs {
		if l.TraceID == "trace-abc" && l.TenantID == "alice" && l.Status == 200 {
			foundTrace = true
		}
	}
	if !foundTrace {
		t.Fatalf("access log missing propagated trace: %+v", logs)
	}
}

func TestRateLimitingWithFakeClock(t *testing.T) {
	up := echoUpstream("ok")
	defer up.Close()
	cfg := baseConfig(1, up.URL)
	cfg.Tenants[0].RatePerSec = 1
	cfg.Tenants[0].Burst = 2
	gw, _, fc := newGatewayForTest(t, cfg)
	srv := httptest.NewServer(gw)
	defer srv.Close()
	limited := 0
	for i := 0; i < 3; i++ {
		resp := doReq(t, srv.URL+"/api/x", "GET", map[string]string{APIKeyHeader: "alice-key"})
		_ = bodyString(t, resp)
		if resp.StatusCode == 429 {
			limited++
		}
	}
	if limited != 1 {
		t.Fatalf("expected exactly 1 rate-limited of 3, got %d", limited)
	}
	// Bob unaffected.
	resp := doReq(t, srv.URL+"/api/x", "GET", map[string]string{APIKeyHeader: "bob-key"})
	if resp.StatusCode != 200 {
		t.Fatalf("bob should be unaffected, got %d", resp.StatusCode)
	}
	_ = bodyString(t, resp)
	// After 1s at rate 1/s, alice gets a token again.
	fc.Advance(time.Second)
	resp = doReq(t, srv.URL+"/api/x", "GET", map[string]string{APIKeyHeader: "alice-key"})
	if resp.StatusCode != 200 {
		t.Fatalf("after refill = %d, want 200", resp.StatusCode)
	}
	_ = bodyString(t, resp)
	if m := gw.Metrics()["api"]; m.RateLimited != 1 {
		t.Fatalf("RateLimited metric = %d, want 1", m.RateLimited)
	}
}

func blockingUpstream(entered chan<- struct{}, release <-chan struct{}, body string) *httptest.Server {
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		entered <- struct{}{}
		<-release
		_, _ = w.Write([]byte(body))
	}))
}

func fireAsync(url string, headers map[string]string) chan int {
	ch := make(chan int, 1)
	go func() {
		req, _ := http.NewRequest("GET", url, nil)
		for k, v := range headers {
			req.Header.Set(k, v)
		}
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			ch <- -1
			return
		}
		_, _ = io.ReadAll(resp.Body)
		resp.Body.Close()
		ch <- resp.StatusCode
	}()
	return ch
}

func waitEntered(t *testing.T, entered <-chan struct{}, n int) {
	t.Helper()
	for i := 0; i < n; i++ {
		select {
		case <-entered:
		case <-time.After(3 * time.Second):
			t.Fatalf("timed out waiting for upstream entry %d/%d", i+1, n)
		}
	}
}

func TestTenantBulkheadIsolation(t *testing.T) {
	entered := make(chan struct{}, 16)
	release := make(chan struct{})
	up := blockingUpstream(entered, release, "ok")
	defer up.Close()
	cfg := baseConfig(1, up.URL)
	cfg.Tenants[0].MaxConcurrent = 1 // alice
	gw, _, _ := newGatewayForTest(t, cfg)
	srv := httptest.NewServer(gw)
	defer srv.Close()

	first := fireAsync(srv.URL+"/api/block", map[string]string{APIKeyHeader: "alice-key"})
	waitEntered(t, entered, 1)
	// Alice's second concurrent request is bulkhead-rejected.
	resp := doReq(t, srv.URL+"/api/block", "GET", map[string]string{APIKeyHeader: "alice-key"})
	_ = bodyString(t, resp)
	if resp.StatusCode != 429 {
		t.Fatalf("alice second concurrent = %d, want 429", resp.StatusCode)
	}
	// Bob (no bulkhead hit) is admitted and reaches upstream.
	bobReq := fireAsync(srv.URL+"/api/block", map[string]string{APIKeyHeader: "bob-key"})
	waitEntered(t, entered, 1)
	close(release)
	if st := <-first; st != 200 {
		t.Fatalf("first = %d", st)
	}
	if st := <-bobReq; st != 200 {
		t.Fatalf("bob = %d", st)
	}
}

func TestPriorityShedding(t *testing.T) {
	entered := make(chan struct{}, 32)
	release := make(chan struct{})
	up := blockingUpstream(entered, release, "ok")
	defer up.Close()
	cfg := baseConfig(1, up.URL) // alice priority 1, bob priority 0
	gw, _, _ := newGatewayForTest(t, cfg)
	gw.SetGlobalLimit(10)
	srv := httptest.NewServer(gw)
	defer srv.Close()

	results := []chan int{}
	for i := 0; i < 8; i++ {
		results = append(results, fireAsync(srv.URL+"/api/block", map[string]string{APIKeyHeader: "alice-key"}))
	}
	waitEntered(t, entered, 8) // global in-flight = 8 = 80% of 10
	// Low-priority bob is shed.
	resp := doReq(t, srv.URL+"/api/block", "GET", map[string]string{APIKeyHeader: "bob-key"})
	_ = bodyString(t, resp)
	if resp.StatusCode != 503 {
		t.Fatalf("low-priority shed = %d, want 503", resp.StatusCode)
	}
	// High-priority alice still admitted (9th).
	ninth := fireAsync(srv.URL+"/api/block", map[string]string{APIKeyHeader: "alice-key"})
	waitEntered(t, entered, 1)
	close(release)
	if st := <-ninth; st != 200 {
		t.Fatalf("high-priority = %d, want 200", st)
	}
	for _, ch := range results {
		if st := <-ch; st != 200 {
			t.Fatalf("filler = %d, want 200", st)
		}
	}
}

func TestCircuitBreakerLifecycle(t *testing.T) {
	var healthy atomic.Bool
	var hits atomic.Int64
	up := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		hits.Add(1)
		if !healthy.Load() {
			w.WriteHeader(http.StatusInternalServerError)
			_, _ = w.Write([]byte("boom"))
			return
		}
		_, _ = w.Write([]byte("recovered"))
	}))
	defer up.Close()
	gw, _, fc := newGatewayForTest(t, baseConfig(1, up.URL))
	srv := httptest.NewServer(gw)
	defer srv.Close()
	hdr := map[string]string{APIKeyHeader: "alice-key"}
	for i := 0; i < 3; i++ {
		resp := doReq(t, srv.URL+"/api/fail", "GET", hdr)
		_ = bodyString(t, resp)
		if resp.StatusCode != 500 {
			t.Fatalf("failure %d = %d, want upstream 500 passthrough", i, resp.StatusCode)
		}
	}
	// Breaker now open: fast 503, upstream not hit.
	resp := doReq(t, srv.URL+"/api/fail", "GET", hdr)
	_ = bodyString(t, resp)
	if resp.StatusCode != 503 {
		t.Fatalf("open breaker = %d, want 503", resp.StatusCode)
	}
	if hits.Load() != 3 {
		t.Fatalf("upstream hits = %d, want 3 (breaker must short-circuit)", hits.Load())
	}
	// After cooldown, a probe succeeds and closes the breaker.
	fc.Advance(31 * time.Second)
	healthy.Store(true)
	resp = doReq(t, srv.URL+"/api/fail", "GET", hdr)
	_ = bodyString(t, resp)
	if resp.StatusCode != 200 {
		t.Fatalf("half-open probe = %d, want 200", resp.StatusCode)
	}
	resp = doReq(t, srv.URL+"/api/fail", "GET", hdr)
	_ = bodyString(t, resp)
	if resp.StatusCode != 200 || hits.Load() != 5 {
		t.Fatalf("closed breaker = %d hits=%d, want 200/5", resp.StatusCode, hits.Load())
	}
}

func TestHotReloadPinsInFlight(t *testing.T) {
	entered := make(chan struct{}, 4)
	release := make(chan struct{})
	up1 := blockingUpstream(entered, release, "upstream-one")
	defer up1.Close()
	up2 := echoUpstream("upstream-two")
	defer up2.Close()
	gw, cp, _ := newGatewayForTest(t, baseConfig(1, up1.URL))
	srv := httptest.NewServer(gw)
	defer srv.Close()

	done := make(chan string, 1)
	go func() {
		req, _ := http.NewRequest("GET", srv.URL+"/api/slow", nil)
		req.Header.Set(APIKeyHeader, "alice-key")
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			done <- "error"
			return
		}
		b, _ := io.ReadAll(resp.Body)
		resp.Body.Close()
		done <- string(b)
	}()
	waitEntered(t, entered, 1)
	// Hot-reload to upstream two while first request is in flight.
	if _, err := cp.Update(baseConfig(2, up2.URL)); err != nil {
		t.Fatal(err)
	}
	close(release) // let the pinned request finish on upstream one
	select {
	case body := <-done:
		if body != "upstream-one" {
			t.Fatalf("in-flight body = %q, want upstream-one", body)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("in-flight request never completed")
	}
	resp := doReq(t, srv.URL+"/api/slow", "GET", map[string]string{APIKeyHeader: "alice-key"})
	body := bodyString(t, resp)
	if !strings.Contains(body, "upstream-two") {
		t.Fatalf("post-reload body = %q, want upstream-two", body)
	}
}

func TestAdminConfigEndpoint(t *testing.T) {
	up1 := echoUpstream("one")
	defer up1.Close()
	up2 := echoUpstream("two")
	defer up2.Close()
	gw, _, _ := newGatewayForTest(t, baseConfig(1, up1.URL))
	srv := httptest.NewServer(gw)
	defer srv.Close()

	resp := doReq(t, srv.URL+AdminConfigPath, "GET", nil)
	body := bodyString(t, resp)
	if resp.StatusCode != 200 || !strings.Contains(body, `"version":1`) {
		t.Fatalf("GET admin = %d %q", resp.StatusCode, body)
	}
	putConfig := func(version uint64, upstream, token string) *http.Response {
		payload, _ := json.Marshal(baseConfig(version, upstream))
		req, _ := http.NewRequest("PUT", srv.URL+AdminConfigPath, bytes.NewReader(payload))
		if token != "" {
			req.Header.Set(AdminTokenHeader, token)
		}
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		return resp
	}
	resp = putConfig(2, up2.URL, "")
	if resp.StatusCode != 401 {
		t.Fatalf("PUT without admin token = %d, want 401", resp.StatusCode)
	}
	_ = bodyString(t, resp)
	resp = putConfig(2, up2.URL, testSecret)
	_ = bodyString(t, resp)
	if resp.StatusCode != 200 {
		t.Fatalf("PUT valid = %d, want 200", resp.StatusCode)
	}
	resp = putConfig(2, up2.URL, testSecret)
	_ = bodyString(t, resp)
	if resp.StatusCode != 409 {
		t.Fatalf("PUT stale version = %d, want 409", resp.StatusCode)
	}
	// New upstream now serves traffic.
	resp = doReq(t, srv.URL+"/api/x", "GET", map[string]string{APIKeyHeader: "alice-key"})
	if body := bodyString(t, resp); !strings.Contains(body, "two") {
		t.Fatalf("after admin reload body = %q", body)
	}
}

func TestAdminConfigRedactsAPIKeys(t *testing.T) {
	gw, _, _ := newGatewayForTest(t, baseConfig(1, "http://127.0.0.1:9000"))
	req := httptest.NewRequest(http.MethodGet, AdminConfigPath, nil)
	rec := httptest.NewRecorder()
	gw.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("GET admin = %d, want 200", rec.Code)
	}
	body := rec.Body.String()
	if strings.Contains(body, "alice-key") || strings.Contains(body, "bob-key") {
		t.Fatalf("unauthenticated GET admin leaked tenant API keys: %q", body)
	}
	if !strings.Contains(body, `"version":1`) {
		t.Fatalf("GET admin missing version: %q", body)
	}
}

func TestRoutePrefixBoundary(t *testing.T) {
	cfg := Config{
		Version: 1,
		Routes: []Route{
			{ID: "api", PathPrefix: "/api", Upstream: "http://127.0.0.1:9000"},
		},
		Tenants: []Tenant{
			{ID: "alice", APIKey: "alice-key", RatePerSec: 100, Burst: 100},
		},
	}
	gw, _, _ := newGatewayForTest(t, cfg)
	// /apiv2 must NOT match route prefix /api (must return 404 before upstream).
	req := httptest.NewRequest(http.MethodGet, "/apiv2/users", nil)
	req.Header.Set(APIKeyHeader, "alice-key")
	rec := httptest.NewRecorder()
	gw.ServeHTTP(rec, req)
	if rec.Code != http.StatusNotFound {
		t.Fatalf("GET /apiv2/users = %d, want 404 (segment boundary)", rec.Code)
	}
}

func BenchmarkControlPlaneSnapshot(b *testing.B) {
	cp, err := NewControlPlane(baseConfig(1, "http://127.0.0.1:9000"))
	if err != nil {
		b.Fatal(err)
	}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_ = cp.Snapshot()
	}
}

func TestControlPlaneActiveLeases(t *testing.T) {
	cp, err := NewControlPlane(baseConfig(1, "http://127.0.0.1:9000"))
	if err != nil {
		t.Fatal(err)
	}
	if cp.ActiveLeases() != 0 {
		t.Fatalf("initial ActiveLeases = %d, want 0", cp.ActiveLeases())
	}
	l1 := cp.Acquire()
	l2 := cp.Acquire()
	if cp.ActiveLeases() != 2 {
		t.Fatalf("ActiveLeases after 2 acquires = %d, want 2", cp.ActiveLeases())
	}
	l1.Release()
	l1.Release() // idempotent release must not double-decrement
	if cp.ActiveLeases() != 1 {
		t.Fatalf("ActiveLeases after duplicate release = %d, want 1", cp.ActiveLeases())
	}
	l2.Release()
	if cp.ActiveLeases() != 0 {
		t.Fatalf("ActiveLeases after all released = %d, want 0", cp.ActiveLeases())
	}
}

func TestSetClockAndConcurrentServeHTTP(t *testing.T) {
	gw, _, _ := newGatewayForTest(t, baseConfig(1, "http://127.0.0.1:9000"))
	fc := &fakeClock{t: time.Unix(1_700_000_500, 0)}
	var wg sync.WaitGroup
	for g := 0; g < 4; g++ {
		wg.Add(1)
		go func(id int) {
			defer wg.Done()
			for i := 0; i < 20; i++ {
				if id%2 == 0 {
					gw.SetClock(fc.Now)
				} else {
					req := httptest.NewRequest(http.MethodGet, "/apiv2/miss", nil)
					rec := httptest.NewRecorder()
					gw.ServeHTTP(rec, req)
					if rec.Code != http.StatusNotFound {
						t.Errorf("ServeHTTP = %d, want 404", rec.Code)
					}
				}
			}
		}(g)
	}
	wg.Wait()
}
