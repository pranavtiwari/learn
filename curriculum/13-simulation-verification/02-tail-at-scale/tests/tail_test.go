package tailscale

import (
	"context"
	"errors"
	"fmt"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func TestPercentile(t *testing.T) {
	if got := Percentile(nil, 99); got != 0 {
		t.Fatalf("expected 0 for empty slice, got %v", got)
	}
	if got := Percentile([]time.Duration{42 * time.Millisecond}, 99); got != 42*time.Millisecond {
		t.Fatalf("expected 42ms for single item, got %v", got)
	}

	samples := make([]time.Duration, 100)
	for i := 0; i < 100; i++ {
		samples[i] = time.Duration(100-i) * time.Millisecond // reverse-sorted input
	}
	firstBefore := samples[0]

	if p50 := Percentile(samples, 50); p50 != 50*time.Millisecond {
		t.Fatalf("expected p50=50ms, got %v", p50)
	}
	if p95 := Percentile(samples, 95); p95 != 95*time.Millisecond {
		t.Fatalf("expected p95=95ms, got %v", p95)
	}
	if p99 := Percentile(samples, 99); p99 != 99*time.Millisecond {
		t.Fatalf("expected p99=99ms, got %v", p99)
	}
	if samples[0] != firstBefore {
		t.Fatal("Percentile mutated caller's slice")
	}
}

func TestHedgedRequestCutsTailLatencyAndCancelsLoser(t *testing.T) {
	client := NewHedgedClient(2, HedgedConfig{
		HedgeDelay: 10 * time.Millisecond,
		MaxHedges:  1,
	})

	var loserCanceled atomic.Bool
	var calls atomic.Int32
	var mu sync.Mutex
	seenReplicas := make(map[int]bool)
	start := time.Now()
	val, err := client.Do(context.Background(), func(ctx context.Context, replica int) (string, error) {
		callNum := calls.Add(1)
		mu.Lock()
		seenReplicas[replica] = true
		mu.Unlock()
		if callNum == 1 {
			select {
			case <-time.After(150 * time.Millisecond):
				return "slow-primary", nil
			case <-ctx.Done():
				loserCanceled.Store(true)
				return "", ctx.Err()
			}
		}
		time.Sleep(2 * time.Millisecond)
		return "fast-hedge", nil
	})
	elapsed := time.Since(start)

	if err != nil || val != "fast-hedge" {
		t.Fatalf("expected ('fast-hedge', nil), got (%q, %v)", val, err)
	}
	if elapsed >= 80*time.Millisecond {
		t.Fatalf("hedged request took too long (%v); expected < 80ms", elapsed)
	}
	if calls.Load() != 2 {
		t.Fatalf("expected 2 attempts (primary + 1 hedge), got %d", calls.Load())
	}
	mu.Lock()
	distinct := len(seenReplicas)
	mu.Unlock()
	if distinct != 2 {
		t.Fatalf("expected 2 distinct replica indices, got %d", distinct)
	}

	// Give the canceled goroutine a brief moment to observe ctx.Done()
	deadline := time.Now().Add(50 * time.Millisecond)
	for !loserCanceled.Load() && time.Now().Before(deadline) {
		time.Sleep(1 * time.Millisecond)
	}
	if !loserCanceled.Load() {
		t.Fatal("expected slow primary replica context to be canceled after hedge succeeded")
	}
}

func TestHedgedRequestNoExtraLoadWhenFast(t *testing.T) {
	client := NewHedgedClient(3, HedgedConfig{
		HedgeDelay: 40 * time.Millisecond,
		MaxHedges:  2,
	})

	var calls atomic.Int32
	val, err := client.Do(context.Background(), func(ctx context.Context, replica int) (string, error) {
		calls.Add(1)
		return fmt.Sprintf("r-%d", replica), nil
	})
	if err != nil || val == "" {
		t.Fatalf("unexpected error: %v", err)
	}
	if calls.Load() != 1 {
		t.Fatalf("fast primary should not trigger any hedged requests; got %d calls", calls.Load())
	}
}

func TestHedgeBudgetPreventsRetryStorm(t *testing.T) {
	// Starts with 2 tokens; refills 0.1 token per request => across 50 requests,
	// total tokens ever available <= 2 + 50*0.1 = 7.
	budget := NewHedgeBudget(2.0, 0.1)
	client := NewHedgedClient(3, HedgedConfig{
		HedgeDelay: 2 * time.Millisecond,
		MaxHedges:  1,
		Budget:     budget,
	})

	var totalCalls atomic.Int32
	for i := 0; i < 50; i++ {
		_, err := client.Do(context.Background(), func(ctx context.Context, replica int) (string, error) {
			totalCalls.Add(1)
			time.Sleep(8 * time.Millisecond)
			return "ok", nil
		})
		if err != nil {
			t.Fatalf("unexpected error on request %d: %v", i, err)
		}
	}

	hedges := int(totalCalls.Load()) - 50
	if hedges > 8 || hedges < 2 {
		t.Fatalf("expected hedges bounded in [2, 8] to prevent retry storm, got %d (totalCalls=%d)", hedges, totalCalls.Load())
	}
}

func TestHedgedRequestImmediateFallbackOnError(t *testing.T) {
	client := NewHedgedClient(2, HedgedConfig{
		HedgeDelay: 200 * time.Millisecond,
		MaxHedges:  1,
	})

	var calls atomic.Int32
	var mu sync.Mutex
	seenReplicas := make(map[int]bool)
	start := time.Now()
	val, err := client.Do(context.Background(), func(ctx context.Context, replica int) (string, error) {
		callNum := calls.Add(1)
		mu.Lock()
		seenReplicas[replica] = true
		mu.Unlock()
		if callNum == 1 {
			return "", errors.New("connection refused")
		}
		return "hedge-ok", nil
	})
	elapsed := time.Since(start)

	if err != nil || val != "hedge-ok" {
		t.Fatalf("expected immediate failover to second replica, got (%q, %v)", val, err)
	}
	if elapsed >= 80*time.Millisecond {
		t.Fatalf("fallback waited for HedgeDelay instead of failing over immediately (%v)", elapsed)
	}
	mu.Lock()
	distinct := len(seenReplicas)
	mu.Unlock()
	if distinct != 2 {
		t.Fatalf("expected 2 distinct replica indices, got %d", distinct)
	}
}

func TestLoadShedderRejectsExcessConcurrency(t *testing.T) {
	ls := NewLoadShedder(2)

	entered := make(chan struct{}, 2)
	release := make(chan struct{})
	var wg sync.WaitGroup
	var okCount, shedCount atomic.Int32

	for i := 0; i < 5; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_, err := ls.Execute(context.Background(), func(ctx context.Context) (string, error) {
				entered <- struct{}{}
				<-release
				return "ok", nil
			})
			if err == nil {
				okCount.Add(1)
			} else if errors.Is(err, ErrOverloaded) {
				shedCount.Add(1)
			} else {
				t.Errorf("unexpected error: %v", err)
			}
		}()
	}

	// Wait until 2 workers are inside Execute, then give remaining 3 time to hit shedder
	for i := 0; i < 2; i++ {
		select {
		case <-entered:
		case <-time.After(500 * time.Millisecond):
			close(release)
			wg.Wait()
			t.Fatal("timed out waiting for workers to enter Execute")
		}
	}
	time.Sleep(15 * time.Millisecond)
	close(release)
	wg.Wait()

	if okCount.Load() != 2 || shedCount.Load() != 3 {
		t.Fatalf("expected 2 succeeded and 3 shed, got ok=%d shed=%d", okCount.Load(), shedCount.Load())
	}
	if ls.Rejected() != 3 {
		t.Fatalf("expected Rejected() == 3, got %d", ls.Rejected())
	}
	if ls.InFlight() != 0 {
		t.Fatalf("expected InFlight() == 0 after completion, got %d", ls.InFlight())
	}
}

func TestFanOutPartialResultsTamesStragglers(t *testing.T) {
	var stragglerCanceled atomic.Bool
	start := time.Now()
	results, err := FanOut(context.Background(), 10, 9, func(ctx context.Context, shard int) (string, error) {
		if shard == 7 {
			select {
			case <-time.After(200 * time.Millisecond):
				return "slow", nil
			case <-ctx.Done():
				stragglerCanceled.Store(true)
				return "", ctx.Err()
			}
		}
		time.Sleep(2 * time.Millisecond)
		return fmt.Sprintf("shard-%d", shard), nil
	})
	elapsed := time.Since(start)

	if err != nil {
		t.Fatalf("FanOut failed: %v", err)
	}
	if len(results) != 9 {
		t.Fatalf("expected 9 partial results, got %d", len(results))
	}
	if elapsed >= 80*time.Millisecond {
		t.Fatalf("FanOut blocked on straggler (%v)", elapsed)
	}

	deadline := time.Now().Add(50 * time.Millisecond)
	for !stragglerCanceled.Load() && time.Now().Before(deadline) {
		time.Sleep(1 * time.Millisecond)
	}
	if !stragglerCanceled.Load() {
		t.Fatal("expected FanOut to cancel slow straggler shard")
	}

	// Fast failure when too many shards error to ever reach minRequired
	startFail := time.Now()
	_, err = FanOut(context.Background(), 10, 9, func(ctx context.Context, shard int) (string, error) {
		if shard < 2 {
			return "", errors.New("shard down")
		}
		time.Sleep(150 * time.Millisecond)
		return "late", nil
	})
	if !errors.Is(err, ErrInsufficientReplicas) {
		t.Fatalf("expected ErrInsufficientReplicas, got %v", err)
	}
	if time.Since(startFail) >= 80*time.Millisecond {
		t.Fatal("FanOut did not fail fast once minRequired became unreachable")
	}
}

func TestHedgeBudgetDirect(t *testing.T) {
	neg := NewHedgeBudget(-5.0, -1.0)
	if neg.Tokens() != 0 || neg.TryAcquire() {
		t.Fatalf("negative init parameters should clamp to 0 tokens, got %v", neg.Tokens())
	}

	b := NewHedgeBudget(1.0, 0.1)
	if !b.TryAcquire() {
		t.Fatal("expected initial TryAcquire on full budget to succeed")
	}
	if b.TryAcquire() {
		t.Fatal("expected TryAcquire on empty budget to fail")
	}
	// 10 * 0.1 in IEEE-754 float64 accumulates to 0.9999999999999999; epsilon tolerance must allow acquire.
	for i := 0; i < 10; i++ {
		b.RecordRequest()
	}
	if !b.TryAcquire() {
		t.Fatalf("expected TryAcquire to succeed after 10x 0.1 refills (tokens=%.17f)", b.Tokens())
	}
	if b.Tokens() < 0 {
		t.Fatalf("expected non-negative token balance after acquire, got %v", b.Tokens())
	}

	// Verify cap at maxTokens.
	for i := 0; i < 50; i++ {
		b.RecordRequest()
	}
	if b.Tokens() > 1.0+1e-12 {
		t.Fatalf("expected tokens capped at maxTokens=1.0, got %v", b.Tokens())
	}
}

func TestHedgedClientAllReplicasFail(t *testing.T) {
	client := NewHedgedClient(3, HedgedConfig{
		HedgeDelay: 5 * time.Millisecond,
		MaxHedges:  2,
	})
	var mu sync.Mutex
	seen := make(map[int]bool)
	sentinel := errors.New("backend unavailable")
	_, err := client.Do(context.Background(), func(ctx context.Context, replica int) (string, error) {
		mu.Lock()
		seen[replica] = true
		mu.Unlock()
		return "", sentinel
	})
	if !errors.Is(err, sentinel) {
		t.Fatalf("expected sentinel error when all replicas fail, got %v", err)
	}
	if len(seen) != 3 {
		t.Fatalf("expected all 3 distinct replicas to be tried, got %v", seen)
	}
}

func TestHedgedClientContextCancellation(t *testing.T) {
	client := NewHedgedClient(2, HedgedConfig{
		HedgeDelay: 10 * time.Millisecond,
		MaxHedges:  1,
	})

	canceledCtx, cancelNow := context.WithCancel(context.Background())
	cancelNow()
	var called atomic.Bool
	_, err := client.Do(canceledCtx, func(ctx context.Context, replica int) (string, error) {
		called.Store(true)
		return "ok", nil
	})
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("expected context.Canceled on pre-canceled context, got %v", err)
	}
	if called.Load() {
		t.Fatal("expected pre-canceled Do not to invoke backend")
	}

	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Millisecond)
	defer cancel()
	_, err = client.Do(ctx, func(ctx context.Context, replica int) (string, error) {
		select {
		case <-time.After(200 * time.Millisecond):
			return "late", nil
		case <-ctx.Done():
			return "", ctx.Err()
		}
	})
	if !errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("expected context.DeadlineExceeded on mid-flight timeout, got %v", err)
	}
}

func TestFanOutBounds(t *testing.T) {
	res, err := FanOut(context.Background(), 5, 0, func(ctx context.Context, shard int) (string, error) {
		return "unused", nil
	})
	if err != nil || len(res) != 0 {
		t.Fatalf("expected ([], nil) for minRequired=0, got (%v, %v)", res, err)
	}

	if _, err := FanOut(context.Background(), 0, 1, func(ctx context.Context, shard int) (string, error) {
		return "", nil
	}); !errors.Is(err, ErrInsufficientReplicas) {
		t.Fatalf("expected ErrInsufficientReplicas for shards=0, got %v", err)
	}

	if _, err := FanOut(context.Background(), 3, 4, func(ctx context.Context, shard int) (string, error) {
		return "", nil
	}); !errors.Is(err, ErrInsufficientReplicas) {
		t.Fatalf("expected ErrInsufficientReplicas for minRequired > shards, got %v", err)
	}

	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, err := FanOut(ctx, 3, 2, func(ctx context.Context, shard int) (string, error) {
		return "ok", nil
	}); !errors.Is(err, context.Canceled) {
		t.Fatalf("expected context.Canceled for pre-canceled FanOut, got %v", err)
	}
}

func BenchmarkHedgedClientFastPath(b *testing.B) {
	budget := NewHedgeBudget(100, 0.1)
	client := NewHedgedClient(3, HedgedConfig{
		HedgeDelay: 10 * time.Millisecond,
		MaxHedges:  1,
		Budget:     budget,
	})
	ctx := context.Background()
	fn := func(ctx context.Context, replica int) (string, error) {
		return "ok", nil
	}

	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		if _, err := client.Do(ctx, fn); err != nil {
			b.Fatal(err)
		}
	}
}
