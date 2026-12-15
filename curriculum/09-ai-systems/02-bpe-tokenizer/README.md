# Lesson 09-02: Byte-Pair Encoding (BPE) Tokenizer from Scratch

**Track:** `09-ai-systems` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min

---

## 1. Why This Matters

Large Language Models do not see characters or words—they see integer **token IDs**. Many subtle LLM quirks (struggling with spelling, arithmetic, trailing whitespace, or non-English token bloat) come directly from **Byte-Pair Encoding (BPE)**.

Why **byte-level** BPE (as used in GPT-2, GPT-4, and Llama 3)?
- Every UTF-8 string is a sequence of raw bytes in `0..255`.
- Starting from a 256-entry byte vocabulary guarantees **zero `<UNK>` (unknown) tokens**—any Unicode text, emoji, or source code can be encoded and decoded losslessly!
- Iteratively merging the most frequent adjacent pairs builds a compact subword vocabulary whose size `vocab_size` is a clean hyperparameter.

---

## 2. Core Mental Model

### Training (`train(text, vocab_size)`)
1. Convert `text` to UTF-8 byte IDs: `ids = list(text.encode("utf-8"))`.
2. Initialize `vocab = {i: bytes([i]) for i in range(256)}` and `merges = {}`.
3. Repeat `vocab_size - 256` times (stopping early if `len(ids) < 2`):
   - Count every adjacent pair `(ids[i], ids[i+1])` via `get_pair_counts(ids)`.
   - Pick the most frequent pair `best_pair` (tie-breaking deterministically by smallest tuple).
   - Assign `new_id = 256 + step`, record `merges[best_pair] = new_id`, and `vocab[new_id] = vocab[p0] + vocab[p1]`.
   - Replace all non-overlapping occurrences of `best_pair` in `ids` with `new_id` via `merge_pair(ids, best_pair, new_id)`.

### Encoding (`encode(text)`) — The Subtle Priority Rule!
When encoding new text, you start from raw UTF-8 bytes `ids`. At each step, multiple pairs present in `ids` might exist in `self.merges`!

**Crucial invariant:** Always merge the pair with the **lowest merge rank (smallest token ID in `self.merges`)**, NOT just the first pair from left to right! Why? Because earlier merges during `train()` created the building blocks that later merges depend on.

### Decoding (`decode(ids)`)
Concatenate `b"".join(self.vocab[i] for i in ids)` and decode with `.decode("utf-8", errors="replace")` (in case an arbitrary token sequence splits a multi-byte UTF-8 character).

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 09-02
```

Open `work/09-02/bpe.py` and implement:
1. `get_pair_counts(ids)` — return `{pair: count}` for all adjacent pairs in `ids`.
2. `merge_pair(ids, pair, new_id)` — replace non-overlapping left-to-right occurrences of `pair` with `new_id` (e.g., `[1, 1, 1]` with pair `(1, 1) -> 256` becomes `[256, 1]`).
3. `BPETokenizer`:
   - `train(text, vocab_size)` (raise `ValueError` if `vocab_size < 256`).
   - `encode(text)` — encode via lowest-rank merge order.
   - `decode(ids)` — decode back to UTF-8 string.

Run the automated test suite & benchmark:
```bash
./learn test 09-02
./learn bench 09-02
```

---

## 4. Further Reading
- Andrej Karpathy, *Let's build the GPT Tokenizer* (`minbpe`)
- Sennrich et al., *Neural Machine Translation of Rare Words with Subword Units* (ACL 2016)
