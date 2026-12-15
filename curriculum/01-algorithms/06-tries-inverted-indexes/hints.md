# Hints for 01-06: Tries, Inverted Indexes & Full-Text Search

## Level 1 — Node/Edge Representation & Tokenization First

Get `tokenize` exact before anything else: lowercase, then
`re.findall(r"[a-z0-9]+", text.lower())` — digits stay glued to letters,
everything else (punctuation, underscores, whitespace) is a separator.
Every other API consumes these tokens.

For the radix trie, a node needs only two fields: `children` (a dict keyed by
the *first character* of each edge label) and `is_terminal`. An edge is a
`(label: str, child)` pair — the label is a whole string, never one character.
Autocomplete is then a walk to the prefix followed by a sorted DFS of that
subtree (visit child edges in label order, collecting terminal words, and stop
early once `limit` words are collected).

## Level 2 — Edge Splitting, Postings, and Phrase Positions

Insert walks down consuming whole edge labels. The interesting case is a
*partial* match at offset `c` inside an edge label:

```text
existing edge: "apple"          inserting "app"  -> split at c=3
existing edge: "apple"          inserting "apply" -> split at c=4 ("appl")
```

```python
split_node = Node()
split_node.children[old_label[c]] = Edge(old_label[c:], old_child)
rest = word[c:]                       # suffix of the new word
if rest == "":
    split_node.is_terminal = True     # new word ends exactly at the split
else:
    leaf = Node(is_terminal=True)
    split_node.children[rest[0]] = Edge(rest, leaf)
parent.children[key] = Edge(old_label[:c], split_node)
```

Increment the word count only when a word becomes terminal that was not
already (`rest == ""` at an existing terminal node means a duplicate insert).

For the index store `term -> {doc_id: [positions]}`, appending positions in
token order (they are naturally sorted) plus each doc's token length.
`search_and` is a two-pointer intersection over the *sorted* postings lists;
`search_or` is a union. `phrase_search` candidate docs come from the first
token's postings; a doc matches iff some start position `p` (from the first
token) has `p+1`, `p+2`, ... present in the following tokens' position sets.

## Level 3 — BM25 Bookkeeping & Autocomplete Reuse

BM25 per distinct query term:

```python
idf = log(1 + (N - df + 0.5) / (df + 0.5))          # df = len(postings[term])
tf_weight = tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avgdl))   # k1=1.5, b=0.75
score[doc] += idf * tf_weight
```

Pitfalls: (1) deduplicate tokenized query terms, or `"apple apple"` triple-
counts; (2) guard `avgdl == 0` (empty index / all-empty docs) before dividing;
(3) sort by `(-score, doc_id)` and filter `score > 0` *before* slicing to `k`,
with `k <= 0` returning `[]` immediately.

For index `autocomplete`, do not rescan the vocabulary: maintain a
`RadixTrie` and insert each term the first time it is seen in
`add_document`, then delegate (lowercasing the prefix, since the vocabulary
is already lowercased by `tokenize`).
