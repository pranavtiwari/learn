# Hints for 16-03: Capstone: Mini Distributed Search Engine (Inverted Index + TF-IDF + Sharding)

## Level 1 — Live-Doc Set First, Score Second

A shard search is three steps: assemble the *live* document set (segment docs that are neither tombstoned nor superseded by a memtable version, plus all memtable docs), intersect with query terms via the postings/tf maps, then BM25-score each candidate with the **caller's** IDF and average length — the shard never computes its own IDF for coordinator queries. Stats follow the same live set: doc count, per-term document frequency over live docs only, and total document length. The coordinator sums DF and lengths across shards; with N total docs, `idf(term) = ln(1 + (N-df+0.5)/(df+0.5))`. Routing is the trick that makes `Delete` cheap: `hash(docID) % numShards` always lands on the same shard, so deletes never broadcast.

### Segment bookkeeping

Keep `mem map[string]*docData`, `segments []*segment` (each with its own `docs` and `postings`), and one shard-level `segDeleted map[string]bool`. Indexing a docID already in a segment adds it to `segDeleted` and puts the new version in `mem`; flushing moves `mem` into a segment wholesale. Deleting removes from `mem` and adds to `segDeleted`. Live set = segment docs not in `segDeleted` and not in `mem`, plus `mem` docs.

## Level 2 — Fan-Out With Deadlines and Hedges

Run each shard's `Search` in its own goroutine feeding a buffered channel. For hedging, wrap the call: start the first request in a goroutine; `select` between its result and a `HedgeAfter` timer — on timeout fire a second identical request into the same buffered channel and take whichever lands first, counting the shard as hedged. The coordinator collects per-shard results against one overall `Timeout` timer: shard channels that haven't answered by then are recorded in `MissingShards` (sorted), `Partial` is set, and partial hits are still merged and returned. Stats failures exclude a shard from the fan-out entirely and pre-mark it missing — compute global IDF only over responding shards, and if *no* shard responds, fall back to empty terms' IDF of 0 rather than dividing by zero.

### Merge determinism

Dedupe by docID keeping the max score (ties: smaller shard ID wins), then sort by `(-score, docID)` before truncating to k. This ordering is what makes top-k assertions stable across runs.

## Level 3 — Coordinator Search Skeleton

```go
func (c *Coordinator) Search(query string, k int, opts SearchOptions) (SearchResponse, error) {
    // 1. gather stats -> N, global DF, totalDL -> idf[term], avgdl
    // 2. per shard: go searchWithHedge(shard, req) -> chan shardOutcome
    // 3. collect until all arrive or opts.Timeout fires:
    //      timeout -> remaining shard ids become MissingShards, Partial=true
    // 4. merge by docID (max score), sort (-score, docID), Hits = top k
}

func searchWithHedge(s Shard, req SearchRequest, hedgeAfter time.Duration) (ShardResult, bool, error) {
    ch := make(chan outcome, 2)
    go func() { r, e := s.Search(req); ch <- outcome{r, e} }()
    if hedgeAfter <= 0 {
        o := <-ch
        return o.res, false, o.err
    }
    timer := time.NewTimer(hedgeAfter)
    select {
    case o := <-ch:
        timer.Stop()
        return o.res, false, o.err
    case <-timer.C:
        go func() { r, e := s.Search(req); ch <- outcome{r, e} }()
        o := <-ch
        return o.res, true, o.err
    }
}
```

Pitfall: the outcome channel must be buffered (≥2) or the losing hedge goroutine blocks forever on send after the coordinator has moved on. Likewise, `Search` on the shard itself must honor `down` before `delay` so failure injection is instant.
