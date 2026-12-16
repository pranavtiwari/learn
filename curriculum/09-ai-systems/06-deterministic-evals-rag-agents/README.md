# Lesson 09-06: Deterministic Evals, RAG & Sandboxed Tool-Calling Agents

**Track:** `09-ai-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 75 min

> Reference: BM25 conventions mirror lesson 01-06 (`curriculum/01-algorithms/06-tries-inverted-indexes/`).

---

## 1. Why This Matters

- **Sparse (BM25) vs. dense (vector) retrieval fail differently.** BM25 excels at exact rare terms ("quokka", error codes, IDs) and is fully deterministic and inspectable. Dense embeddings capture paraphrase but need a learned model — here we deliberately use an MD5 *hashing* embedding instead: deterministic, stdlib-only, no downloads, and honest about its limits (similar words are dissimilar unless they share tokens or collide in a bucket).
- **Score scales are incomparable across retrievers**, so production hybrid search (Elasticsearch, Vespa, pgvector hybrids) fuses by *rank* with Reciprocal Rank Fusion rather than blending raw scores.
- **Unvalidated tool calls are a correctness and safety hole.** A model that hallucinates argument types must get structured feedback and a retry — never a blind `func(**args)` call — and the loop must be bounded so a confused model cannot spin forever.
- **Evals belong in CI.** Recall@k, MRR, and a simple citation-grounding check turn "the RAG feels better" into a reproducible number that fails a build when retrieval regresses.

## 2. Core Mental Model

```text
                      query
                        |
          +-------------+-------------+
          v                           v
   BM25Index.search            VectorIndex.search
   (exact terms, idf)          (MD5-hash embedding, cosine)
          |                           |
   ranking1 (doc_ids)          ranking2 (doc_ids)
          +-------------+-------------+
                        v
              reciprocal_rank_fusion
        score(doc) = sum over rankings 1/(k + rank), k=60
                        v
                   top-k doc_ids
```

```text
model_fn(messages) ──► {"type": "tool_call", "name", "args"}
                              │
                    validate_tool_args ──errors──► append {"role":"tool",
                              │                     "error": ...} ──► retry
                              │ ok
                              ▼
                    tool.func(**args) ──► append {"role":"tool",
                                                  "result": ...} ──► model_fn
   {"type": "final", "content": ...} ──► AgentResult   (or AgentLoopError
                                                          at max_steps)
```

### Contracts (all in `rag.py`)

- `tokenize(text)`: lowercase, maximal `[a-z0-9]+` tokens.
- `BM25Index.add_document(doc_id, text)` — `ValueError` on duplicate id. `search(query, k=10)`: BM25 with `k1=1.5`, `b=0.75`, `idf = ln(1 + (N-df+.5)/(df+.5))` (lesson 01-06 rules); only scores `> 0`; sorted `(-score, doc_id)`; `k <= 0` → `[]`.
- `embed_text(text, dim=128)`: per token, bucket `int(md5(token)[:8], 16) % dim` incremented by 1.0, then L2-normalized (zero vector stays zero). `cosine_similarity(a, b)` is `0.0` if either norm is zero. **Caveat:** this is a placeholder embedding with no learned semantics — it makes the *pipeline* (index, cosine, fusion, eval) testable deterministically; swap in a real model behind the same interface in production.
- `VectorIndex(dim=128)`: stores `embed_text` per doc (`ValueError` on duplicate); `search` returns cosine scores `> 0` only, sorted `(-score, doc_id)`; `k <= 0` → `[]`.
- `reciprocal_rank_fusion(rankings, k=60)`: deduplicate each ranking first (preserving first occurrence and compacting subsequent ranks, e.g. `["a", "a", "b"]` becomes `["a", "b"]` with ranks 1 and 2), then assign 1-based ranks `1 / (k + rank)`; sorted `(-score, doc_id)`.
- `HybridRetriever(bm25=None, vector=None, rrf_k=60)`: missing indexes are default-constructed; expose `.bm25` / `.vector`. `add_document` adds to both. `search(query, k=5)` fuses the *full* positive-score rankings of both indexes via RRF and returns the top `k` (`k <= 0` → `[]`).
- `Tool(name, description, parameters, func)` (frozen dataclass); `parameters` is a minimal schema `{"type": "object", "properties": {name: {"type": "string"|"number"|"integer"|"boolean"}}, "required": [...]}`.
- `validate_tool_args(tool, args) -> list[str]`: errors for missing required properties, unknown properties, and type mismatches; `[]` means valid. `bool` is **not** an `integer`/`number` (Python `bool` subclasses `int` — reject it explicitly); plain `int` *is* a valid `number`; a `float` is never a valid `integer`.
- `ToolExecutor(tools, max_steps=5).run(model_fn) -> AgentResult`: `model_fn(messages)` returns `{"type": "final", "content": ...}` or `{"type": "tool_call", "name": ..., "args": {...}}`. Unknown tools, invalid args, and unsupported response types are fed back as `{"role": "tool", "error": ...}` messages and the loop continues; `func` is never called with invalid args (if `func` itself raises, that propagates). `AgentResult.steps` counts `model_fn` invocations (`tool_calls` records successful `(name, args, result)`). Exhausting the budget raises `AgentLoopError` with `.steps == max_steps`.
- Metrics: `recall_at_k = |relevant ∩ retrieved[:k]| / |relevant|` (empty relevant → `0.0`; `k <= 0` → `ValueError`), `precision_at_k = |…| / k`, `reciprocal_rank` = `1/rank` of the first hit for a doc id (else `0.0`). `exact_match` normalizes case and whitespace. `answer_is_grounded(answer, contexts)`: every answer token of length >= 3 must appear in the union of context tokens; an answer with no such tokens is not grounded.
- `run_eval(search_fn, cases, k=5) -> EvalReport`: per case, recall/RR are computed over `retrieved[:k]` (RR = first hit of *any* relevant doc); a case passes iff `relevant` is non-empty and `relevant ⊆ set(retrieved[:k])` (`k <= 0` raises `ValueError`). `per_case` dicts carry `{query, recall, rr, passed, retrieved}` with the full returned ranking. Empty case list → zeroed aggregates.

### Failure modes to respect

Hash collisions can give disjoint texts a small positive cosine; dedupe within rankings before assigning RRF ranks; never let `retrieved[:k]` with negative `k` slice from the end (guard `k <= 0`); and bound every agent loop — retries consume steps.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 09-06
```

Open `work/09-06/rag.py` and implement:

1. `tokenize`, `BM25Index`, `embed_text`, `cosine_similarity`, `VectorIndex` — sparse and dense sides mirroring lesson 01-06's BM25.
2. `reciprocal_rank_fusion` and `HybridRetriever` — rank-based fusion of both indexes.
3. `Tool`, `validate_tool_args`, `AgentLoopError`, `AgentResult`, `ToolExecutor` — the bounded, schema-validated loop with error feedback.
4. `recall_at_k`, `precision_at_k`, `reciprocal_rank`, `exact_match`, `answer_is_grounded`, `EvalCase`, `EvalReport`, `run_eval` — the CI eval harness.

Run the automated test suite:

```bash
./learn test 09-06
./learn test 09-06 --solution   # reference implementation, for comparison
```

---

## 4. Further Reading

- Cormack, Clarke & Büttcher, "Reciprocal Rank Fusion outperforms Condorcet and individual learning to rank" (SIGIR 2009) — the RRF paper behind the fusion formula above.
- Khattab & Zaharia, "ColBERT: Efficient and Effective Passage Search via Contextualized Late Interaction over BERT" (SIGIR 2020) — a learned dense/late-interaction successor to first-stage retrieval.
- Ron Kohavi, "Online experimentation at Microsoft" / Kohavi et al., *Trustworthy Online Controlled Experiments at Scale* — evaluating ranking and retrieval changes without fooling yourself.
- Robertson & Zaragoza, "The Probabilistic Relevance Framework: BM25 and Beyond" (2009) — the theory behind the sparse half of this hybrid.
