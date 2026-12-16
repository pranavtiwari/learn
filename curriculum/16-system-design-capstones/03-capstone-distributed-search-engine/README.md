# Lesson 16-03: Capstone: Mini Distributed Search Engine (Inverted Index + TF-IDF + Sharding)

**Track:** `16-system-design-capstones` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 120 min
**Prerequisite:** 01-06, 06-03, 13-02

> Reference: 01-06 built a single-node inverted index with BM25. Real search (Elasticsearch, Lucene, Vespa) shards that index and fans queries out — which breaks scoring unless statistics are global. This capstone is the coordinator + shard design that keeps rankings consistent.

---

## 1. Why This Matters

Sharding a full-text search index across $S$ machines looks straightforward until you examine the ranking formula. In BM25 (and TF-IDF), **term frequency (TF)** is local to a single document, so any shard holding that document knows its exact TF. **Inverse document frequency (IDF)** and **average document length (`AvgDL`)**, however, are **corpus-wide statistics**. If each shard computes IDF using only its own local shard documents, a rare word that happened to land twice on `shard-0` and fifty times on `shard-1` receives wildly different IDF weights on the two shards—corrupting the merged top-$k$ list so poorer documents on small or skewed shards outrank better matches elsewhere.

Production search engines solve this with a **two-phase scatter-gather (DFS Query-Then-Fetch)** protocol: phase 1 collects lightweight per-shard corpus statistics (`DocCount`, `DF` per query term, `TotalDL`) and computes a single **global IDF** and **global `AvgDL`** on the coordinator; phase 2 fans the query out with those global statistics so every shard computes scores on the exact same scale before merging top-$k$.

At the same time, scatter-gather introduces a **tail-latency amplification** trap: waiting for all $S$ shards means query latency equals the *slowest* shard. As Jeff Dean and Luiz Barroso showed in *The Tail at Scale*, coordinators tame stragglers with two complementary levers—**bounded deadlines with partial results** and **hedged requests**—while each shard maintains a **memtable + immutable segments** layout with tombstones so live indexing never blocks concurrent searchers.

---

## 2. Core Mental Model

### Near-Real-Time Shard Storage (Memtable + Immutable Segments)

```text
Index(doc) ──► tokenize(Title x2 + Text x1) ──► memtable[docID] = {tf, dl}
                                                  (tombstones any prior segment copy)
Flush()    ──► freeze memtable into immutable segment{docs, postings, deleted}
Delete(id) ──► drop from memtable + mark segDeleted[docID] = true (tombstone)
Search()   ──► scan live memtable docs + live segment postings (skip tombstones)
```

Each `SearchShard` models Lucene's near-real-time segment architecture:
- **Immediate visibility:** `Index(doc)` writes directly into the mutable `memtable` so newly indexed documents are searchable immediately before any `Flush()`. If `doc.ID` already existed in an older flushed segment, that older copy is marked superseded/tombstoned so it is never double-counted in `DocCount()`, `Stats()`, or `Search()`.
- **Title boosting & tokenization:** `Tokenize(text)` lowercases ASCII/Unicode letters and digits and splits on non-alphanumeric boundaries. A document's `Title` tokens count **twice** (`+2` per occurrence) toward both term frequency `tf` and document length `dl`, while `Text` tokens count **once** (`+1`).
- **Immutable segments:** `Flush()` freezes the current `memtable` into an append-only `segment` with inverted `postings[term][docID] = tf` and resets the `memtable`. Reads hold `RLock` and never mutate segments, skipping any `docID` present in `segDeleted` or overridden by a newer segment/memtable entry.

### Coordinator: Two-Phase Global-IDF Scatter-Gather & BM25

```text
Client Search(query, k, opts)
   │
   ├─► Phase 1 (Stats Fan-out): call shard.Stats() across all shards concurrently
   │       aggregate: N = sum(DocCount), TotalDL = sum(TotalDL), DF[t] = sum(DF[t])
   │       global AvgDL = TotalDL / N
   │       global IDF[t] = ln(1 + (N - DF[t] + 0.5) / (DF[t] + 0.5))
   │
   └─► Phase 2 (Search Fan-out): send SearchRequest{Terms, K, IDF, AvgDL, Params}
           each shard scores unique query terms using BM25:
             score(doc) = sum_{t in uniqueTerms} IDF[t] * (tf*(k1+1)) / (tf + k1*(1 - b + b*dl/AvgDL))
           coordinator merges all hits (max Score per DocID), sorts Score desc then DocID asc, returns top k
```

Writes (`Index` / `Delete`) do **not** broadcast: the coordinator routes `docID` deterministically via `hash(docID) % len(shards)`. Queries treat `query` as a **set of unique tokenized terms** so repeating a word in the query string does not artificially double its weight, while duplicate occurrences inside a document's `tf` map naturally increase its TF component (with diminishing returns governed by `k1 = 1.2`, `b = 0.75`).

### Worked Trace: Timeouts, Partial Results & Hedging

Suppose a 3-shard cluster receives `Search("raft consensus", k=5, SearchOptions{Timeout: 50ms, HedgeAfter: 15ms})`, and `shard-2` has an injected `120ms` delay (`SetDelay(120ms)`):

1. **t = 0 ms:** Coordinator launches `Search` RPCs to `shard-0`, `shard-1`, and `shard-2` concurrently.
2. **t = 2 ms:** `shard-0` and `shard-1` reply cleanly. `shard-2` has not replied yet.
3. **t = 15 ms:** `HedgeAfter` timer fires for `shard-2`. Coordinator dispatches a second hedged `Search` call to `shard-2` and records `HedgedShards++` (first successful response for that shard wins).
4. **t = 50 ms:** Overall `Timeout` expires before either `shard-2` attempt completes. Coordinator does **not** return an error—it merges the hits from `shard-0` and `shard-1`, appends `"shard-2"` to `MissingShards`, sets `Partial = true`, and returns the degraded top-5 results!

### Failure Modes & Edge Cases

- **Invalid inputs & empty clusters:** `k <= 0` or empty `doc.ID` must return `ErrInvalidInput`. Indexing or deleting on a coordinator with zero registered shards returns `ErrNoShards` / `false`; **searching** an empty cluster returns an empty, non-partial `SearchResponse{}` with `nil` error.
- **Shard down during Phase 1 (`Stats`) vs. Phase 2 (`Search`):** If a shard fails `Stats()` (e.g., `SetDown(true)` returns `ErrShardDown`) or times out under `Timeout`, record it in `MissingShards`, set `Partial = true`, and compute global IDF from the healthy responders (deduplicating `MissingShards` if the shard fails in both phases). If all shards have `DocCount == 0`, skip Phase 2 or return empty hits cleanly without dividing `TotalDL / N` by zero!
- **Document update across flushes:** If `doc-1` is indexed, flushed into segment 0, and later updated with new text in the `memtable` (or a new segment), `DocCount()` must still count `doc-1` **once**, and searches must score only the **latest** version of `doc-1`.
- **Cross-shard duplicate `DocID`:** If two manually registered `Shard` mocks return hits with the same `DocID`, merge by keeping the **highest `Score`** (breaking ties deterministically by `DocID` ascending).
- **Concurrency & race safety:** `SearchShard` uses `sync.RWMutex` and `Coordinator` guards shard slices and response aggregation cleanly so concurrent indexing, flushing, hedging goroutines, and timeout cancellation pass `-race` cleanly without leaking goroutines.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 16-03
```

Open `work/16-03/` (package `distsearch`) and implement both files:

1. **`shard.go` (`SearchShard` & helpers)**:
   - `Tokenize(text string) []string` — lowercase letter/digit tokenization.
   - `NewSearchShard(id string)`, `ID()`, `SetDelay(d)`, `SetDown(down)` — failure/latency simulation hooks (`SetDown` makes `Stats` and `Search` return `ErrShardDown`; `SetDelay` sleeps during `Search`).
   - `Index(doc Document) error`, `Delete(docID string) bool`, `Flush()`, `DocCount() int` — memtable + immutable segment lifecycle with title 2x weighting and tombstone handling.
   - `Stats() (ShardStats, error)` — returns live `DocCount`, per-term `DF` map, and `TotalDL`.
   - `Search(req SearchRequest) (ShardResult, error)` — scores live matching documents using caller-supplied `req.IDF`, `req.AvgDL`, and `req.Params`, returning top `req.K` sorted by `Score` desc, `DocID` asc.
2. **`coordinator.go` (`Coordinator`)**:
   - `NewCoordinator(shards []Shard)`, `NewSearchCluster(numShards)`, `RegisterShard(s *SearchShard)`, `Shards() []string`.
   - `Index(doc Document) error`, `Delete(docID string) bool`, `FlushAll()` — deterministic `hash(docID) % numShards` routing.
   - `Search(query string, k int, opts SearchOptions) (SearchResponse, error)` — two-phase global-IDF scatter-gather with `Timeout` partial responses (`Partial`, `MissingShards`) and `HedgeAfter` duplicate fan-out (`HedgedShards`).

Run the automated test suite:

```bash
./learn test 16-03
```

---

## 4. Further Reading

- S. Robertson & H. Zaragoza, *The Probabilistic Relevance Framework: BM25 and Beyond* (FnTIR 2009) — BM25 derivation and why IDF must be global.
- Jeffrey Dean & Luiz André Barroso, *The Tail at Scale* (CACM 2013) — [papers/the-tail-at-scale.md](../../../papers/the-tail-at-scale.md)
- Sergey Melnik et al., *Dremel: Interactive Analysis of Web-Scale Datasets* (VLDB 2010) — [papers/dremel.md](../../../papers/dremel.md) (scatter-gather fan-out trees and partial straggler tolerance)
- Jeffrey Dean & Sanjay Ghemawat, *MapReduce: Simplified Data Processing on Large Clusters* — [papers/mapreduce.md](../../../papers/mapreduce.md)
- Elasticsearch Reference, *Distributed Search Execution (DFS Query Then Fetch)* & Apache Lucene `IndexWriter` near-real-time segment architecture.
