package distsearch

import (
	"fmt"
	"hash/fnv"
	"sort"
	"sync"
	"time"
)

// SearchOptions controls fan-out deadlines and hedging.
type SearchOptions struct {
	Timeout    time.Duration // <=0: wait for all shards
	HedgeAfter time.Duration // <=0: no hedging
}

// SearchResponse is the merged coordinator result.
type SearchResponse struct {
	Hits          []Hit
	Partial       bool
	MissingShards []string
	HedgedShards  int
}

// Coordinator fans queries out to shards with global-IDF scoring.
type Coordinator struct {
	mu          sync.Mutex
	shards      []Shard
	indexShards []*SearchShard
}

func NewCoordinator(shards []Shard) *Coordinator {
	return &Coordinator{shards: append([]Shard(nil), shards...)}
}

// NewSearchCluster builds a coordinator over n concrete search shards.
func NewSearchCluster(numShards int) *Coordinator {
	c := &Coordinator{}
	for i := 0; i < numShards; i++ {
		c.RegisterShard(NewSearchShard(shardName(i)))
	}
	return c
}

func shardName(i int) string { return fmt.Sprintf("shard-%d", i) }

// RegisterShard adds a concrete shard for both search and routed indexing.
func (c *Coordinator) RegisterShard(s *SearchShard) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.shards = append(c.shards, s)
	c.indexShards = append(c.indexShards, s)
}

// Shards returns the registered shard ids.
func (c *Coordinator) Shards() []string {
	c.mu.Lock()
	defer c.mu.Unlock()
	out := make([]string, 0, len(c.shards))
	for _, s := range c.shards {
		out = append(out, s.ID())
	}
	sort.Strings(out)
	return out
}

func (c *Coordinator) owningShard(docID string) *SearchShard {
	c.mu.Lock()
	defer c.mu.Unlock()
	if len(c.indexShards) == 0 {
		return nil
	}
	h := fnv.New32a()
	_, _ = h.Write([]byte(docID))
	return c.indexShards[h.Sum32()%uint32(len(c.indexShards))]
}

// Index routes doc to its owning shard by hash(docID) % numShards.
func (c *Coordinator) Index(doc Document) error {
	s := c.owningShard(doc.ID)
	if s == nil {
		return ErrNoShards
	}
	return s.Index(doc)
}

// Delete routes to the owning shard; false if the doc was not live there.
func (c *Coordinator) Delete(docID string) bool {
	s := c.owningShard(docID)
	if s == nil {
		return false
	}
	return s.Delete(docID)
}

func (c *Coordinator) FlushAll() {
	c.mu.Lock()
	shards := append([]*SearchShard(nil), c.indexShards...)
	c.mu.Unlock()
	for _, s := range shards {
		s.Flush()
	}
}

type shardOutcome struct {
	shardID string
	result  ShardResult
	err     error
	hedged  bool
}

func searchWithHedge(s Shard, req SearchRequest, hedgeAfter time.Duration) shardOutcome {
	ch := make(chan shardOutcome, 2)
	call := func() {
		res, err := s.Search(req)
		ch <- shardOutcome{shardID: s.ID(), result: res, err: err}
	}
	go call()
	if hedgeAfter <= 0 {
		return <-ch
	}
	timer := time.NewTimer(hedgeAfter)
	defer timer.Stop()
	select {
	case o := <-ch:
		return o
	case <-timer.C:
		go call()
		o := <-ch
		o.hedged = true
		return o
	}
}

// Search executes a scatter-gather BM25 query with global IDF.
// Shards that error or miss opts.Timeout are reported in
// MissingShards with Partial=true; collected hits are still returned.
func (c *Coordinator) Search(query string, k int, opts SearchOptions) (SearchResponse, error) {
	if k <= 0 {
		return SearchResponse{}, fmt.Errorf("%w: k must be positive", ErrInvalidInput)
	}
	c.mu.Lock()
	shards := append([]Shard(nil), c.shards...)
	c.mu.Unlock()
	if len(shards) == 0 {
		return SearchResponse{Hits: []Hit{}}, nil
	}
	terms := uniqueTerms(Tokenize(query))

	// Phase 1: global statistics from responding shards.
	type statResult struct {
		id    string
		stats ShardStats
		err   error
	}
	statCh := make(chan statResult, len(shards))
	// Overall deadline spans both phases; Phase 1 (Stats) gets at most half
	// the timeout budget so a hung shard in Stats never starves Phase 2.
	var deadline <-chan struct{}
	var statsDeadline <-chan struct{}
	if opts.Timeout > 0 {
		done := make(chan struct{})
		timer := time.AfterFunc(opts.Timeout, func() { close(done) })
		defer timer.Stop()
		deadline = done

		statsDone := make(chan struct{})
		statsBudget := opts.Timeout / 2
		if statsBudget <= 0 {
			statsBudget = 1
		}
		statsTimer := time.AfterFunc(statsBudget, func() { close(statsDone) })
		defer statsTimer.Stop()
		statsDeadline = statsDone
	}
	for _, s := range shards {
		go func(s Shard) {
			st, err := s.Stats()
			statCh <- statResult{id: s.ID(), stats: st, err: err}
		}(s)
	}
	globalDF := map[string]int{}
	totalDocs, totalDL := 0, 0
	var live []Shard
	missing := []string{}
	statsSeen := map[string]bool{}
stats:
	for range shards {
		var sr statResult
		select {
		case sr = <-statCh:
		case <-statsDeadline:
			break stats
		}
		statsSeen[sr.id] = true
		if sr.err != nil {
			missing = append(missing, sr.id)
			continue
		}
		totalDocs += sr.stats.DocCount
		totalDL += sr.stats.TotalDL
		for term, df := range sr.stats.DF {
			globalDF[term] += df
		}
		for _, s := range shards {
			if s.ID() == sr.id {
				live = append(live, s)
			}
		}
	}
	for _, s := range shards {
		if !statsSeen[s.ID()] {
			missing = append(missing, s.ID()) // stats phase timed out
		}
	}
	avgdl := 0.0
	if totalDocs > 0 {
		avgdl = float64(totalDL) / float64(totalDocs)
	}
	req := SearchRequest{
		Query:  query,
		Terms:  terms,
		K:      k,
		IDF:    GlobalIDF(globalDF, totalDocs, terms),
		AvgDL:  avgdl,
		Params: DefaultBM25Params(),
	}

	// Phase 2: scatter-gather with optional hedging + deadline.
	outcomes := make(chan shardOutcome, len(live))
	for _, s := range live {
		go func(s Shard) {
			outcomes <- searchWithHedge(s, req, opts.HedgeAfter)
		}(s)
	}
	best := map[string]Hit{}
	hedged := 0
	remaining := map[string]bool{}
	for _, s := range live {
		remaining[s.ID()] = true
	}
collect:
	for len(remaining) > 0 {
		select {
		case o := <-outcomes:
			delete(remaining, o.shardID)
			if o.hedged {
				hedged++
			}
			if o.err != nil {
				missing = append(missing, o.shardID)
				continue
			}
			for _, h := range o.result.Hits {
				if cur, ok := best[h.DocID]; !ok || h.Score > cur.Score ||
					(h.Score == cur.Score && h.ShardID < cur.ShardID) {
					best[h.DocID] = h
				}
			}
		case <-deadline:
			for id := range remaining {
				missing = append(missing, id)
			}
			break collect
		}
	}
	sort.Strings(missing)
	hits := make([]Hit, 0, len(best))
	for _, h := range best {
		hits = append(hits, h)
	}
	sortHits(hits)
	if len(hits) > k {
		hits = hits[:k]
	}
	return SearchResponse{
		Hits:          hits,
		Partial:       len(missing) > 0,
		MissingShards: missing,
		HedgedShards:  hedged,
	}, nil
}
