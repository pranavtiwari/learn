# Lesson 16-03: Capstone: Mini Distributed Search Engine (Inverted Index + TF-IDF + Sharding)

**Track:** `16-system-design-capstones` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 120 min
**Prerequisite:** 01-06, 06-03, 13-02

> Reference: 01-06 built a single-node inverted index with BM25. Real search (Elasticsearch, Lucene, Vespa) shards that index and fans queries out — which breaks scoring unless statistics are global. This capstone is the coordinator + shard design that keeps rankings consistent.

---

## 1. Why This Matters

A query hitting ten shards faces a consistency trap: TF is local to a document, but **IDF is a corpus statistic**. If each shard scores with its local IDF, a term rare on shard A but common globally gets inflated there, and the merged top-k is meaningless. Production coordinators therefore collect per-shard document frequencies first, compute **global IDF** once, and ship it with the query so every shard scores identically. The second trap is latency: scatter-gather latency is the *slowest* shard's latency, so coordinators use timeouts with partial results (13-02's hedged requests) instead of failing the whole query when one shard straggles. This capstone builds that coordinator over shard nodes with near-real-time segment indexing: writes land in a searched-immediately memtable, flush into immutable segments, and deletes/upserts are tombstones that readers skip without blocking.

---

## 2. Core Mental Model

### 2.1 Shard = segments + memtable

```text
SearchShard
  memtable:  mutable map docID -> {tf, dl}          (searched immediately)
  segments:  immutable postings lists per flush      (deleted/superseded docs tombstoned)
```

`Index` writes the memtable (upsert: a segment copy of the same docID becomes tombstoned). `Flush` freezes the memtable into a new segment. `Delete` drops the memtable entry and tombstones any segment copy. Readers never block behind flushes; they skip tombstoned/superseded docIDs. Document length and term frequencies count `Title` tokens twice plus `Text` tokens once (title boost). Tokenization lowercases and keeps letter/digit runs.

### 2.2 Coordinator = global stats, scatter, merge

```text
query -> terms -> gather Stats() from shards -> global DF/IDF + avg length
      -> SearchRequest{terms, global IDF, avgdl, k} to every shard (concurrent)
      -> merge hits (max score per doc), sort score desc / docID asc, top-k
```

BM25 per term: `idf * tf*(k1+1) / (tf + k1*(1 - b + b*dl/avgdl))` with `idf = ln(1 + (N - df + 0.5)/(df + 0.5))`, `k1=1.2`, `b=0.75` defaults. Queries are treated as a *set* of unique terms. Documents are routed to shards by `hash(docID) % numShards`, so the coordinator's `Index`/`Delete` need no broadcast.

### 2.3 Timeouts, partial results, hedging

`SearchOptions.Timeout` bounds the whole fan-out: shards that miss the deadline (or error) land in `MissingShards`, `Partial=true`, and the hits collected so far are still returned — a degraded answer beats an error for search. `HedgeAfter` launches a duplicate request to a shard that hasn't answered within the interval (13-02); the first response wins and `HedgedShards` counts shards where a hedge fired. Failure injection for tests/simulations: `Shard.SetDown(bool)` (every call errors) and `Shard.SetDelay(d)` (every Search sleeps).

**Edge cases:** `k <= 0` is an error; indexing an empty doc ID errors; searching an empty cluster returns an empty, non-partial response; a shard down at stats time is excluded and reported missing. Duplicate docIDs across shards (only possible via manual shard registration) merge by max score.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 16-03
```

Open `work/16-03/` (`shard.go`, `coordinator.go`) and implement:

1. **Shard** — `Tokenize`, `NewSearchShard`, `Index`, `Delete`, `Flush`, `DocCount`, `Stats` (live docs: doc count, per-term DF, total length), `Search` (BM25 with caller-supplied global IDF/avgdl, duplicate terms in a doc counted from tf maps).
2. **Coordinator** — `NewSearchCluster(n)`, `RegisterShard`, `Index`/`Delete` routing, `FlushAll`, and `Search(query, k, opts)` with global-IDF scatter-gather, timeout/partial handling, and hedging per §2.2–2.3.

Run the automated test suite:

```bash
./learn test 16-03
```

---

## 4. Further Reading

- S. Robertson & H. Zaragoza, "The Probabilistic Relevance Framework: BM25 and Beyond" — the BM25 derivation and why IDF is global.
- Elasticsearch documentation, "Distributed search" — scatter-gather phases, shard-local vs. DFS query-then-fetch for correct global scoring.
- J. Dean & L. Barroso, "The Tail at Scale" (13-02) — hedged requests as the canonical straggler mitigation.
- Lucene `IndexWriter`/`NearRealTime` readers — segment flush and tombstone deletes without reader blocking.
