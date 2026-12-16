package distsearch

import (
	"fmt"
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
func (c *Coordinator) RegisterShard(s *SearchShard) {}

// Shards returns the registered shard ids.
func (c *Coordinator) Shards() []string {
	return nil
}

// Index routes doc to its owning shard by hash(docID) % numShards.
func (c *Coordinator) Index(doc Document) error {
	return ErrNotImplemented
}

// Delete routes to the owning shard; false if the doc was not live there.
func (c *Coordinator) Delete(docID string) bool {
	return false
}

func (c *Coordinator) FlushAll() {}

// Search executes a scatter-gather BM25 query with global IDF.
func (c *Coordinator) Search(query string, k int, opts SearchOptions) (SearchResponse, error) {
	return SearchResponse{}, ErrNotImplemented
}
