package distsearch

import (
	"errors"
	"sync"
	"time"
)

var (
	ErrNotImplemented = errors.New("TODO: not implemented")
	ErrShardDown      = errors.New("search shard is down")
	ErrNoShards       = errors.New("coordinator has no shards")
	ErrInvalidInput   = errors.New("invalid input")
)

// Tokenize lowercases text and splits it into letter/digit runs.
func Tokenize(text string) []string {
	return nil
}

// Document is one indexed unit. Title tokens count twice toward tf/dl.
type Document struct {
	ID    string
	Title string
	Text  string
}

// BM25Params tunes BM25 scoring.
type BM25Params struct {
	K1 float64
	B  float64
}

func DefaultBM25Params() BM25Params {
	return BM25Params{K1: 1.2, B: 0.75}
}

// Hit is one scored result.
type Hit struct {
	DocID   string
	Score   float64
	ShardID string
}

// SearchRequest is the coordinator->shard fan-out payload.
type SearchRequest struct {
	Query string
	Terms []string
	K     int
	IDF   map[string]float64
	AvgDL float64
	Params BM25Params
}

// ShardResult is a shard's top hits.
type ShardResult struct {
	Hits []Hit
}

// ShardStats is a shard's live corpus statistics.
type ShardStats struct {
	DocCount int
	DF       map[string]int
	TotalDL  int
}

// Shard is one search node as seen by the coordinator.
type Shard interface {
	ID() string
	Search(SearchRequest) (ShardResult, error)
	Stats() (ShardStats, error)
}

// SearchShard is a single-node inverted index with segments + memtable.
type SearchShard struct {
	id         string
	mu         sync.RWMutex
	mem        map[string]*docData
	segments   []*segment
	segDeleted map[string]bool
	delay      time.Duration
	down       bool
}

type docData struct {
	doc Document
	tf  map[string]int
	dl  int
}

type segment struct {
	docs     map[string]*docData
	postings map[string]map[string]int
	deleted  map[string]bool
}

func NewSearchShard(id string) *SearchShard {
	return &SearchShard{id: id, mem: map[string]*docData{}, segDeleted: map[string]bool{}}
}

func (s *SearchShard) ID() string { return s.id }

// SetDelay makes every Search sleep for d (failure/latency injection).
func (s *SearchShard) SetDelay(d time.Duration) {}
// SetDown makes every Search/Stats fail with ErrShardDown.
func (s *SearchShard) SetDown(down bool) {}

func (s *SearchShard) Index(doc Document) error {
	return ErrNotImplemented
}

func (s *SearchShard) Delete(docID string) bool {
	return false
}

func (s *SearchShard) Flush() {}

func (s *SearchShard) DocCount() int {
	return 0
}

func (s *SearchShard) Search(req SearchRequest) (ShardResult, error) {
	return ShardResult{}, ErrNotImplemented
}

func (s *SearchShard) Stats() (ShardStats, error) {
	return ShardStats{}, ErrNotImplemented
}
