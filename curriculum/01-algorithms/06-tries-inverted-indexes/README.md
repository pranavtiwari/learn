# Lesson 01-06: Tries, Inverted Indexes & Full-Text Search

**Track:** `01-algorithms` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 01-02

---

## 1. Why This Matters

Search is an inverted problem. A forward index answers *"what words are in this
document?"* — but a search engine must answer the reverse, for millions of
documents: *"which documents contain this word?"* The **inverted index** does
exactly that: a dictionary from each term to a **postings list** of the documents
containing it. Boolean AND/OR queries become sorted-list intersection/union over
postings; phrase queries become positional checks; ranking applies BM25 weights
over the matched documents.

Prefix features need a different structure. A **trie** stores words by their
characters so all words sharing a prefix share a path — ideal for autocomplete.
A plain trie wastes a node (and a dict) per character; a **radix (Patricia)
trie** compresses single-child chains into one edge labelled with a whole
string, keeping lookup at `O(prefix length)` while using far fewer nodes.
Production search mixes both: Lucene/Elasticsearch inverted indexes for
documents, plus trie/FST structures for terms and completions.

---

## 2. Core Mental Model

### 2.1 Radix compression and edge splitting

In a plain trie, `app`, `apple`, and `apply` allocate one node per character
along a shared chain. In a radix trie, an edge carries the remaining string::

```text
plain trie (one node per character):          radix trie (edges labelled with strings):

root                                          root
 └─ a                                          └─ "app" ● word
     └─ p                                         ├─ "le" ● apple
         └─ p ● app                              └─ "ly" ● apply
             ├─ l
             │   ├─ e ● apple                    Insert "apple" first: one edge "apple".
             │   └─ y ● apply                    Insert "app": word ends mid-edge ->
             ...(more nodes for "le"/"ly")        SPLIT edge into "app" + "le".
                                                  Insert "apply": diverges mid-edge ->
                                                  SPLIT into "appl" + "e" / "y".
```

Insert algorithm, from the root: consume whole edge labels while they match.
When the remaining word diverges from an edge label at offset `c`, **split**
that edge at `c`: the old suffix becomes a child of a new intermediate node,
and the new word's suffix becomes another child (or the intermediate node
itself is terminal, if the inserted word ends exactly at the split point).
Invariants: sibling edge labels start with different characters; every
terminal node is exactly one word; no non-terminal node has a single child
(that chain would be one compressed edge).

### 2.2 Inverted indexes: sorted postings + intersection

Tokenize each document first (lowercase; tokens are `[a-z0-9]+` runs). For each
term store a **postings list** of doc_ids, kept **sorted**, plus — for phrase
queries — the **positions** at which the term occurs inside each document, and
the document length in tokens for BM25. Sortedness is the whole trick:

- `search_and(terms)`: two-pointer **intersection** of sorted postings lists,
  `O(sum of list lengths)` worst case, typically far less with galloping/skip
  pointers on skewed lists (the production refinement to note and reason about
  in the exercise below).
- `search_or(terms)`: merge/union of the lists, then sort/deduplicate.
- `postings(term)`: the list itself (`[]` when the term is absent).

### 2.3 Phrase search is a positional constraint

Two documents can both contain `quick` and `brown` without containing the
*phrase* "quick brown": only positions decide. A phrase matches a document iff
some position `p` holds the first token and `p+1, p+2, ...` hold the following
tokens. That is why postings store `term -> {doc: [positions]}` rather than
bare doc sets. `"brown quick"` must not match a document saying "quick brown".

### 2.4 BM25: TF saturation + IDF + length normalisation

Raw term frequency over-rewards long documents that repeat a word. BM25 fixes
each failure mode: TF **saturates** (the 10th occurrence barely matters),
**IDF** weights rare terms above common ones, and length normalisation
discounts terms in long documents (`dl` vs average `avgdl`):

```text
score(doc, query) = Σ_{t in distinct(query terms), t in doc} idf(t) · tf'(t, doc)

idf(t)  = ln( 1 + (N - df + 0.5) / (df + 0.5) )          N = #docs, df = #docs with t
tf'(t)  = tf · (k1 + 1) / ( tf + k1 · (1 - b + b · dl/avgdl) ),   k1 = 1.5, b = 0.75
```

Return only `score > 0` hits, best first; exact score ties break by ascending
`doc_id` so results are deterministic. Query terms are tokenized and
deduplicated; an empty/absent-term query scores nothing.

### 2.5 Complexity summary

| Operation | Cost |
|---|---|
| Radix insert / contains | `O(len(word))` |
| Radix autocomplete | `O(len(prefix) + m)` for `m` reported words (sorted DFS, early stop at `limit`) |
| `add_document` | `O(tokens)` plus first-seen-vocabulary trie inserts |
| `postings` | `O(postings)` to copy the sorted list |
| `search_and` / `search_or` | linear in total postings inspected |
| `phrase_search` | bounded by first token's postings × positions checked |
| `bm25_search` | `O(matching postings)` for the distinct query terms |

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 01-06
```

Open `work/01-06/searchindex.py` and implement:

1. **`tokenize(text: str) -> list[str]`** — `re.findall(r"[a-z0-9]+", text.lower())`.
2. **`RadixTrie`** — compressed Patricia trie (string-labelled edges, split on insert):
   - `insert(word)` — `ValueError` on the empty word; re-inserting is a no-op.
   - `__contains__(word)`, `__len__` (number of words), `__iter__` (sorted words).
   - `autocomplete(prefix, limit=10)` — all inserted words with the prefix,
     lexicographically sorted, capped at `limit`; `limit <= 0` gives `[]`.
     The prefix may end in the middle of an edge label.
3. **`InvertedIndex`**:
   - `add_document(doc_id, text)` — `ValueError` on duplicate `doc_id`; store
     `term -> {doc: sorted positions}` and document lengths; maintain a
     `RadixTrie` over the vocabulary.
   - `document_count` property; `postings(term)` (sorted, `[]` if absent).
   - `search_and(terms)` (all terms; empty input `[]`) and `search_or(terms)`
     (union), both sorted — reason in your implementation about intersecting
     the sorted postings rather than scanning every document.
   - `phrase_search(phrase)` — tokenize; consecutive positions in order;
     single token ≡ `postings`; empty phrase `[]`.
   - `bm25_search(query, k=10)` — formula in §2.4; `(doc_id, score)` pairs with
     `score > 0`, sorted by `(-score, doc_id)`, capped at `k` (`k <= 0` → `[]`).
   - `autocomplete(prefix, limit=10)` — vocabulary terms via the internal trie.

Run the test suite:

```bash
./learn test 01-06
```

---

## 4. Further Reading

- Christopher D. Manning, Prabhakar Raghavan & Hinrich Schütze, *Introduction to Information Retrieval* (Cambridge UP, 2008) — Ch. 1 (Boolean retrieval & postings), Ch. 2 (tokenization, positional indexes), Ch. 4 (phrase queries), Ch. 11 (probabilistic/BM25 ranking).
- Stephen Robertson & Hugo Walker, "Some simple effective approximations to the BM25 weighting scheme", *Proc. SIGIR '94* — the paper behind the `k1`/`b` saturation and length-normalisation formula.
- D. R. Morrison, "PATRICIA — Practical Algorithm To Retrieve Information Coded in Alphanumeric", *Journal of the ACM* 15(4), 1968 — the original compressed-trie paper.
- Elasticsearch documentation, "Term-level queries" and the Lucene `PostingsEnum`/inverted-index design notes — how production engines store & intersect postings (del_ta/frame-of-reference compression, skip data) beyond this lesson's plain lists.
