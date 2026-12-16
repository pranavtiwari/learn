package distsearch

import (
	"errors"
	"fmt"
	"math"
	"sort"
	"strings"
	"sync"
	"time"
	"unicode"
)

var (
	ErrNotImplemented = errors.New("TODO: not implemented")
	ErrShardDown      = errors.New("search shard is down")
	ErrNoShards       = errors.New("coordinator has no shards")
	ErrInvalidInput   = errors.New("invalid input")
)

// Tokenize lowercases text and splits it into letter/digit runs.
func Tokenize(text string) []string {
	var out []string
	var cur []rune
	flush := func() {
		if len(cur) > 0 {
			out = append(out, string(cur))
			cur = cur[:0]
		}
	}
	for _, r := range strings.ToLower(text) {
		if unicode.IsLetter(r) || unicode.IsDigit(r) {
			cur = append(cur, r)
		} else {
			flush()
		}
	}
	flush()
	return out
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
	Query  string
	Terms  []string
	K      int
	IDF    map[string]float64
	AvgDL  float64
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
func (s *SearchShard) SetDelay(d time.Duration) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.delay = d
}

// SetDown makes every Search/Stats fail with ErrShardDown.
func (s *SearchShard) SetDown(down bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.down = down
}

func analyze(doc Document) *docData {
	tf := map[string]int{}
	dl := 0
	for _, tok := range Tokenize(doc.Title) {
		tf[tok] += 2
		dl += 2
	}
	for _, tok := range Tokenize(doc.Text) {
		tf[tok]++
		dl++
	}
	return &docData{doc: doc, tf: tf, dl: dl}
}

// Index upserts doc into the memtable (searchable immediately).
func (s *SearchShard) Index(doc Document) error {
	if doc.ID == "" {
		return fmt.Errorf("%w: empty document ID", ErrInvalidInput)
	}
	dd := analyze(doc)
	s.mu.Lock()
	defer s.mu.Unlock()
	s.tombstoneSegmentsLocked(doc.ID)
	s.mem[doc.ID] = dd
	return nil
}

// tombstoneSegmentsLocked marks every existing segment copy of docID as
// deleted. Tombstones are per segment, so a later copy of the doc flushed
// into a newer segment stays visible. Reports whether a live copy existed.
func (s *SearchShard) tombstoneSegmentsLocked(docID string) bool {
	wasLive := false
	for _, seg := range s.segments {
		if _, ok := seg.docs[docID]; ok && !seg.deleted[docID] {
			seg.deleted[docID] = true
			wasLive = true
		}
	}
	return wasLive
}

// Delete removes docID from the memtable and tombstones any segment copy.
func (s *SearchShard) Delete(docID string) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	wasLive := false
	if _, ok := s.mem[docID]; ok {
		wasLive = true
		delete(s.mem, docID)
	}
	if s.tombstoneSegmentsLocked(docID) {
		wasLive = true
	}
	return wasLive
}

// Flush freezes the memtable into a new immutable segment.
func (s *SearchShard) Flush() {
	s.mu.Lock()
	defer s.mu.Unlock()
	if len(s.mem) == 0 {
		return
	}
	seg := &segment{
		docs:     make(map[string]*docData, len(s.mem)),
		postings: map[string]map[string]int{},
		deleted:  map[string]bool{},
	}
	for id, dd := range s.mem {
		seg.docs[id] = dd
		for term, tf := range dd.tf {
			if seg.postings[term] == nil {
				seg.postings[term] = map[string]int{}
			}
			seg.postings[term][id] = tf
		}
	}
	s.segments = append(s.segments, seg)
	s.mem = map[string]*docData{}
}

// liveDocsLocked returns the currently visible documents. Caller holds mu.
func (s *SearchShard) liveDocsLocked() map[string]*docData {
	live := map[string]*docData{}
	for _, seg := range s.segments {
		for id, dd := range seg.docs {
			if seg.deleted[id] {
				continue
			}
			if _, superseded := s.mem[id]; superseded {
				continue
			}
			live[id] = dd
		}
	}
	for id, dd := range s.mem {
		live[id] = dd
	}
	return live
}

func (s *SearchShard) DocCount() int {
	s.mu.RLock()
	defer s.mu.RUnlock()
	return len(s.liveDocsLocked())
}

func (s *SearchShard) Stats() (ShardStats, error) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	if s.down {
		return ShardStats{}, ErrShardDown
	}
	live := s.liveDocsLocked()
	st := ShardStats{DocCount: len(live), DF: map[string]int{}}
	for _, dd := range live {
		st.TotalDL += dd.dl
		for term := range dd.tf {
			st.DF[term]++
		}
	}
	return st, nil
}

// Search scores live documents with the caller-supplied global IDF/BM25
// parameters and returns at most req.K hits (score desc, docID asc).
func (s *SearchShard) Search(req SearchRequest) (ShardResult, error) {
	s.mu.RLock()
	down, delay := s.down, s.delay
	s.mu.RUnlock()
	if down {
		return ShardResult{}, ErrShardDown
	}
	if delay > 0 {
		time.Sleep(delay)
	}
	terms := req.Terms
	if len(terms) == 0 && req.Query != "" {
		terms = Tokenize(req.Query)
	}
	terms = uniqueTerms(terms)
	k := req.K
	if k <= 0 {
		k = 10
	}
	params := req.Params
	if params.K1 == 0 && params.B == 0 {
		params = DefaultBM25Params()
	}
	s.mu.RLock()
	defer s.mu.RUnlock()
	avgdl := req.AvgDL
	if avgdl <= 0 {
		live := s.liveDocsLocked()
		total, n := 0, 0
		for _, dd := range live {
			total += dd.dl
			n++
		}
		if n > 0 {
			avgdl = float64(total) / float64(n)
		} else {
			avgdl = 1
		}
	}
	// Candidate generation via postings lists (segments) plus a memtable
	// scan, instead of scoring every live document.
	candidates := map[string]*docData{}
	for _, seg := range s.segments {
		for _, term := range terms {
			for id := range seg.postings[term] {
				if seg.deleted[id] {
					continue
				}
				if _, superseded := s.mem[id]; superseded {
					continue
				}
				candidates[id] = seg.docs[id]
			}
		}
	}
	for id, dd := range s.mem {
		candidates[id] = dd
	}
	hits := []Hit{}
	for id, dd := range candidates {
		score := 0.0
		matched := false
		for _, term := range terms {
			tf, ok := dd.tf[term]
			if !ok {
				continue
			}
			matched = true
			idf := req.IDF[term] // 0 when coordinator didn't supply it
			norm := float64(tf) + params.K1*(1-params.B+params.B*float64(dd.dl)/avgdl)
			score += idf * (float64(tf) * (params.K1 + 1)) / norm
		}
		if matched {
			hits = append(hits, Hit{DocID: id, Score: score, ShardID: s.id})
		}
	}
	sortHits(hits)
	if len(hits) > k {
		hits = hits[:k]
	}
	return ShardResult{Hits: hits}, nil
}

// GlobalIDF computes BM25 IDF for term lists from corpus statistics.
// Exported helper used by the coordinator (and handy in tests).
func GlobalIDF(df map[string]int, totalDocs int, terms []string) map[string]float64 {
	out := make(map[string]float64, len(terms))
	for _, term := range terms {
		dfv := float64(df[term])
		n := float64(totalDocs)
		out[term] = math.Log(1 + (n-dfv+0.5)/(dfv+0.5))
	}
	return out
}

func uniqueTerms(terms []string) []string {
	seen := map[string]bool{}
	out := []string{}
	for _, t := range terms {
		if t == "" || seen[t] {
			continue
		}
		seen[t] = true
		out = append(out, t)
	}
	return out
}

func sortHits(hits []Hit) {
	sort.Slice(hits, func(i, j int) bool {
		if hits[i].Score != hits[j].Score {
			return hits[i].Score > hits[j].Score
		}
		return hits[i].DocID < hits[j].DocID
	})
}
