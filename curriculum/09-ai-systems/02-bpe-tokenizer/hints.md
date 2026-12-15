# Hints for 09-02: Byte-Pair Encoding (BPE) Tokenizer

## Level 1 — `get_pair_counts` & `merge_pair`
For `get_pair_counts(ids)`:
```python
counts: dict[tuple[int, int], int] = {}
for pair in zip(ids, ids[1:]):
    counts[pair] = counts.get(pair, 0) + 1
```
For `merge_pair(ids, pair, new_id)`: walk with an index `i = 0`. If `i + 1 < len(ids)` and `(ids[i], ids[i+1]) == pair`, append `new_id` and advance `i += 2`; otherwise append `ids[i]` and advance `i += 1`.

## Level 2 — Deterministic Tie-Breaking in `train`
If two pairs have the exact same frequency, pick the lexicographically smaller pair tuple:
```python
best_pair = min(counts, key=lambda p: (-counts[p], p))
```
If `counts` is empty (`len(ids) < 2`), break out of the training loop cleanly.

## Level 3 — Lowest-Rank Merging in `encode`
```python
ids = list(text.encode("utf-8"))
while len(ids) >= 2:
    stats = get_pair_counts(ids)
    # Find the pair present in `stats` that has the lowest merge ID in `self.merges`
    pair = min(stats, key=lambda p: self.merges.get(p, float("inf")))
    if pair not in self.merges:
        break
    ids = merge_pair(ids, pair, self.merges[pair])
return ids
```
Notice how clean that is: if no pair in `ids` is in `self.merges`, `min(...)` yields a pair with `float("inf")` and `if pair not in self.merges: break` exits immediately!
