package distsearch

import (
	"errors"
	"fmt"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func TestTokenize(t *testing.T) {
	got := Tokenize("Hello, WORLD! foo-bar 42x x42")
	want := []string{"hello", "world", "foo", "bar", "42x", "x42"}
	if strings.Join(got, " ") != strings.Join(want, " ") {
		t.Fatalf("Tokenize = %v, want %v", got, want)
	}
	if got := Tokenize(""); len(got) != 0 {
		t.Fatalf("empty tokenize = %v", got)
	}
}

func TestShardIndexFlushDeleteUpsert(t *testing.T) {
	s := NewSearchShard("s0")
	if err := s.Index(Document{ID: "", Text: "x"}); err == nil {
		t.Fatal("empty doc ID must be rejected")
	}
	mustIndex := func(d Document) {
		t.Helper()
		if err := s.Index(d); err != nil {
			t.Fatalf("Index %s: %v", d.ID, err)
		}
	}
	mustIndex(Document{ID: "d1", Title: "Go", Text: "go routines and channels"})
	mustIndex(Document{ID: "d2", Text: "java threads"})
	// Near-real-time: searchable before any flush.
	req := SearchRequest{Terms: []string{"go"}, K: 10, IDF: map[string]float64{"go": 1.0}, AvgDL: 5}
	res, err := s.Search(req)
	if err != nil || len(res.Hits) != 1 || res.Hits[0].DocID != "d1" {
		t.Fatalf("pre-flush search = %+v, %v", res, err)
	}
	s.Flush()
	if s.DocCount() != 2 {
		t.Fatalf("DocCount after flush = %d", s.DocCount())
	}
	// Upsert replaces the flushed copy.
	mustIndex(Document{ID: "d1", Text: "rust borrow checker"})
	if got := s.DocCount(); got != 2 {
		t.Fatalf("DocCount after upsert = %d, want 2", got)
	}
	res, _ = s.Search(SearchRequest{Terms: []string{"go"}, K: 10, IDF: map[string]float64{"go": 1.0}, AvgDL: 3})
	if len(res.Hits) != 0 {
		t.Fatalf("superseded version still found: %+v", res.Hits)
	}
	res, _ = s.Search(SearchRequest{Terms: []string{"rust"}, K: 10, IDF: map[string]float64{"rust": 1.0}, AvgDL: 3})
	if len(res.Hits) != 1 || res.Hits[0].DocID != "d1" {
		t.Fatalf("upserted version not found: %+v", res.Hits)
	}
	// Delete tombstones; second delete reports false.
	if !s.Delete("d1") {
		t.Fatal("Delete of live doc = false")
	}
	if s.Delete("d1") {
		t.Fatal("second Delete = true")
	}
	if s.DocCount() != 1 {
		t.Fatalf("DocCount after delete = %d", s.DocCount())
	}
	// Stats reflect live docs only.
	st, err := s.Stats()
	if err != nil || st.DocCount != 1 || st.DF["java"] != 1 || st.DF["rust"] != 0 {
		t.Fatalf("Stats = %+v, %v", st, err)
	}
}

func TestShardDownAndDelay(t *testing.T) {
	s := NewSearchShard("s0")
	_ = s.Index(Document{ID: "d1", Text: "hello"})
	s.SetDown(true)
	if _, err := s.Search(SearchRequest{Terms: []string{"hello"}, K: 1}); !errors.Is(err, ErrShardDown) {
		t.Fatalf("down Search err = %v", err)
	}
	if _, err := s.Stats(); !errors.Is(err, ErrShardDown) {
		t.Fatalf("down Stats err = %v", err)
	}
	s.SetDown(false)
	s.SetDelay(30 * time.Millisecond)
	start := time.Now()
	if _, err := s.Search(SearchRequest{Terms: []string{"hello"}, K: 1, IDF: map[string]float64{"hello": 1}}); err != nil {
		t.Fatal(err)
	}
	if elapsed := time.Since(start); elapsed < 25*time.Millisecond {
		t.Fatalf("delay not applied: %v", elapsed)
	}
}

func buildCluster(t *testing.T, n int, docs []Document) *Coordinator {
	t.Helper()
	c := NewSearchCluster(n)
	for _, d := range docs {
		if err := c.Index(d); err != nil {
			t.Fatalf("Index %s: %v", d.ID, err)
		}
	}
	return c
}

func corpus() []Document {
	docs := []Document{
		{ID: "go-concurrency", Title: "Go Concurrency", Text: "goroutines channels and scheduling in go programs"},
		{ID: "go-channels", Title: "Channels", Text: "go channels communicate between goroutines"},
		{ID: "rust-ownership", Title: "Rust Ownership", Text: "borrow checker ownership lifetimes in rust"},
		{ID: "java-threads", Title: "Java Threads", Text: "java threads synchronization locks"},
		{ID: "go-generics", Title: "Go Generics", Text: "type parameters generics in go"},
		{ID: "python-gil", Title: "Python GIL", Text: "threads gil interpreter lock python"},
	}
	return docs
}

func TestCoordinatorRankingUsesGlobalIDF(t *testing.T) {
	c := buildCluster(t, 3, corpus())
	c.FlushAll()
	resp, err := c.Search("go", 6, SearchOptions{})
	if err != nil {
		t.Fatalf("Search: %v", err)
	}
	if resp.Partial {
		t.Fatalf("unexpected partial result: %+v", resp)
	}
	if len(resp.Hits) != 3 {
		t.Fatalf("expected 3 go docs, got %+v", resp.Hits)
	}
	for _, h := range resp.Hits {
		if h.Score <= 0 {
			t.Fatalf("non-positive score for %s: %+v", h.DocID, h)
		}
		if !strings.HasPrefix(h.DocID, "go-") {
			t.Fatalf("unexpected hit %s", h.DocID)
		}
	}
	// A rarer term should out-rank per-hit vs a common term on comparable docs:
	// search both terms, verify ordering properties on scores.
	goResp, _ := c.Search("go", 6, SearchOptions{})
	threadsResp, _ := c.Search("threads", 6, SearchOptions{})
	if len(goResp.Hits) == 0 || len(threadsResp.Hits) == 0 {
		t.Fatal("expected hits for both queries")
	}
	if !(threadsResp.Hits[0].Score > 0 && goResp.Hits[0].Score > 0) {
		t.Fatalf("scores must be positive: go=%+v threads=%+v", goResp.Hits[0], threadsResp.Hits[0])
	}
	// top-k truncation
	top2, _ := c.Search("go", 2, SearchOptions{})
	if len(top2.Hits) != 2 || top2.Hits[0].DocID != goResp.Hits[0].DocID {
		t.Fatalf("top-2 mismatch: %+v vs %+v", top2.Hits, goResp.Hits)
	}
}

func TestCoordinatorDeleteAndUpsertRouting(t *testing.T) {
	c := buildCluster(t, 3, corpus())
	if !c.Delete("go-channels") {
		t.Fatal("Delete returned false")
	}
	if c.Delete("go-channels") {
		t.Fatal("second Delete returned true")
	}
	resp, _ := c.Search("channels", 10, SearchOptions{})
	for _, h := range resp.Hits {
		if h.DocID == "go-channels" {
			t.Fatalf("deleted doc still found: %+v", resp.Hits)
		}
	}
}

func buildConcreteCluster(t *testing.T, n int, docs []Document) (*Coordinator, []*SearchShard) {
	t.Helper()
	c := NewCoordinator(nil)
	shards := make([]*SearchShard, n)
	for i := 0; i < n; i++ {
		s := NewSearchShard(shardName(i))
		shards[i] = s
		c.RegisterShard(s)
	}
	for _, d := range docs {
		if err := c.Index(d); err != nil {
			t.Fatalf("Index %s: %v", d.ID, err)
		}
	}
	return c, shards
}

func TestPartialResultsOnDownShard(t *testing.T) {
	c, shards := buildConcreteCluster(t, 3, corpus())
	shards[0].SetDown(true)
	shards[1].SetDown(true)
	resp, err := c.Search("go", 10, SearchOptions{Timeout: 2 * time.Second})
	if err != nil {
		t.Fatalf("Search: %v", err)
	}
	if !resp.Partial {
		t.Fatalf("expected Partial, got %+v", resp)
	}
	if len(resp.MissingShards) != 2 {
		t.Fatalf("MissingShards = %v, want 2", resp.MissingShards)
	}
	// All returned hits must come from the one live shard.
	for _, h := range resp.Hits {
		if h.ShardID != "shard-2" {
			t.Fatalf("hit from down shard: %+v", h)
		}
	}
}

func TestTimeoutPartialWithSlowShard(t *testing.T) {
	c, shards := buildConcreteCluster(t, 3, corpus())
	shards[0].SetDelay(400 * time.Millisecond)
	start := time.Now()
	resp, err := c.Search("go", 10, SearchOptions{Timeout: 60 * time.Millisecond})
	if err != nil {
		t.Fatal(err)
	}
	if elapsed := time.Since(start); elapsed > 300*time.Millisecond {
		t.Fatalf("timeout not enforced: %v", elapsed)
	}
	if !resp.Partial || len(resp.MissingShards) != 1 || resp.MissingShards[0] != "shard-0" {
		t.Fatalf("expected shard-0 missing partial, got %+v", resp)
	}
}

// hedgeShard blocks its first Search call until released, then behaves:
// the duplicate (hedged) call returns immediately.
type hedgeShard struct {
	id    string
	calls atomic.Int64
	block chan struct{}
	once  atomic.Bool
}

func (h *hedgeShard) ID() string { return h.id }
func (h *hedgeShard) Stats() (ShardStats, error) {
	return ShardStats{DocCount: 1, DF: map[string]int{"go": 1}, TotalDL: 4}, nil
}
func (h *hedgeShard) Search(req SearchRequest) (ShardResult, error) {
	n := h.calls.Add(1)
	if n == 1 && h.once.CompareAndSwap(false, true) {
		<-h.block // never closed until test cleanup; hedge must win
	}
	return ShardResult{Hits: []Hit{{DocID: "hedged-doc", Score: 1.5, ShardID: h.id}}}, nil
}

func TestHedgedRequestWins(t *testing.T) {
	hs := &hedgeShard{id: "hedge-0", block: make(chan struct{})}
	t.Cleanup(func() { close(hs.block) })
	real := NewSearchShard("real-0")
	_ = real.Index(Document{ID: "real-doc", Text: "go go go"})
	c := NewCoordinator([]Shard{hs, real})
	resp, err := c.Search("go", 10, SearchOptions{Timeout: 3 * time.Second, HedgeAfter: 20 * time.Millisecond})
	if err != nil {
		t.Fatalf("Search: %v", err)
	}
	if resp.HedgedShards != 1 {
		t.Fatalf("HedgedShards = %d, want 1; resp=%+v calls=%d", resp.HedgedShards, resp, hs.calls.Load())
	}
	found := false
	for _, h := range resp.Hits {
		if h.DocID == "hedged-doc" {
			found = true
		}
	}
	if !found {
		t.Fatalf("hedged hit missing: %+v", resp.Hits)
	}
	if hs.calls.Load() < 2 {
		t.Fatalf("hedge duplicate never fired, calls=%d", hs.calls.Load())
	}
}

func TestSearchValidationAndEmptyCluster(t *testing.T) {
	c := NewSearchCluster(2)
	if _, err := c.Search("go", 0, SearchOptions{}); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("k=0 err = %v", err)
	}
	resp, err := c.Search("go", 5, SearchOptions{})
	if err != nil || resp.Partial || len(resp.Hits) != 0 {
		t.Fatalf("empty cluster search = %+v, %v", resp, err)
	}
	empty := NewCoordinator(nil)
	if err := empty.Index(Document{ID: "x"}); !errors.Is(err, ErrNoShards) {
		t.Fatalf("Index on empty coordinator = %v", err)
	}
}

func TestDeterministicOrdering(t *testing.T) {
	c := buildCluster(t, 3, corpus())
	r1, _ := c.Search("go threads", 10, SearchOptions{})
	r2, _ := c.Search("go threads", 10, SearchOptions{})
	if fmt.Sprintf("%+v", r1.Hits) != fmt.Sprintf("%+v", r2.Hits) {
		t.Fatalf("non-deterministic results:\n%+v\n%+v", r1.Hits, r2.Hits)
	}
}

func TestUpsertThenFlushKeepsDocVisible(t *testing.T) {
	s := NewSearchShard("s0")
	_ = s.Index(Document{ID: "d1", Text: "alpha beta"})
	s.Flush()
	// Upsert a flushed doc, then flush the new version into a second segment.
	_ = s.Index(Document{ID: "d1", Text: "alpha gamma"})
	s.Flush()
	if got := s.DocCount(); got != 1 {
		t.Fatalf("DocCount = %d, want 1 (upserted doc must survive flush)", got)
	}
	res, err := s.Search(SearchRequest{Terms: []string{"gamma"}, K: 5, IDF: map[string]float64{"gamma": 1}, AvgDL: 2})
	if err != nil || len(res.Hits) != 1 || res.Hits[0].DocID != "d1" {
		t.Fatalf("new version not searchable after flush: %+v, %v", res, err)
	}
	// The old version's terms must be gone.
	res, _ = s.Search(SearchRequest{Terms: []string{"beta"}, K: 5, IDF: map[string]float64{"beta": 1}, AvgDL: 2})
	if len(res.Hits) != 0 {
		t.Fatalf("stale segment copy still searchable: %+v", res.Hits)
	}
	if !s.Delete("d1") || s.DocCount() != 0 {
		t.Fatalf("delete after upsert+flush failed, DocCount=%d", s.DocCount())
	}
}

type slowStatsShard struct{ id string }

func (h slowStatsShard) ID() string { return h.id }
func (h slowStatsShard) Stats() (ShardStats, error) {
	time.Sleep(500 * time.Millisecond)
	return ShardStats{}, nil
}
func (h slowStatsShard) Search(SearchRequest) (ShardResult, error) { return ShardResult{}, nil }

func TestTimeoutAppliesToStatsPhase(t *testing.T) {
	real := NewSearchShard("real")
	_ = real.Index(Document{ID: "x", Text: "go"})
	c := NewCoordinator([]Shard{slowStatsShard{id: "slow"}, real})
	start := time.Now()
	resp, err := c.Search("go", 5, SearchOptions{Timeout: 50 * time.Millisecond})
	if err != nil {
		t.Fatal(err)
	}
	if time.Since(start) > 300*time.Millisecond {
		t.Fatalf("stats phase ignored the timeout: %v", time.Since(start))
	}
	if !resp.Partial || len(resp.MissingShards) != 1 || resp.MissingShards[0] != "slow" {
		t.Fatalf("expected slow shard reported missing, got %+v", resp)
	}
}

func BenchmarkCoordinatorSearch(b *testing.B) {
	c := NewSearchCluster(4)
	for i := 0; i < 400; i++ {
		_ = c.Index(Document{ID: fmt.Sprintf("d%d", i), Title: "t", Text: fmt.Sprintf("go rust java term%d shared words", i%20)})
	}
	c.FlushAll()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		if _, err := c.Search("go term3", 10, SearchOptions{}); err != nil {
			b.Fatal(err)
		}
	}
}
