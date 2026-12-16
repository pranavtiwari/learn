# Lesson 09-02: Byte-Pair Encoding (BPE) Tokenizer from Scratch

**Track:** `09-ai-systems` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min

---

## 1. Why This Matters

Large Language Models never see characters or words directly — they process sequences of integer **token IDs**. Many surprising LLM behaviors trace directly to tokenization: struggling with character-level spelling, treating `" apple"` and `"apple"` as unrelated embeddings, failing multi-digit arithmetic across arbitrary splits, and consuming 3–5× more context tokens on non-English prose or code indentation.

Before subword tokenization, NLP faced a rigid trade-off. **Word-level tokenizers** keep sequences short, but every rare word or unseen identifier collapses to `<UNK>`, losing information and bloating embedding tables. **Byte-level tokenizers** eliminate `<UNK>` completely, but inflate sequence lengths 4–10× — quadratically increasing self-attention cost ($O(T^2)$) and forcing models to relearn spelling from raw bytes.

**Byte-level Byte-Pair Encoding (BPE)**, used by GPT-2, GPT-4, and Llama 3, resolves both problems. Starting from all 256 UTF-8 byte values (`0..255`) and iteratively merging the most frequent adjacent pairs up to `vocab_size` achieves **zero `<UNK>` tokens**, **100% lossless UTF-8 round-tripping** across arbitrary Unicode and emoji, and tunable compression.

---

## 2. Core Mental Model

### Byte-Level UTF-8 Foundation

Every Python `str` encodes deterministically into raw bytes `0..255` via `text.encode("utf-8")`. Multi-byte UTF-8 characters decompose naturally into 2–4 byte IDs:

```text
"café"  ──encode("utf-8")──►  [99, 97, 102, 195, 169]   ('c'=99, 'a'=97, 'f'=102, 'é'=[195, 169])
"🚀"    ──encode("utf-8")──►  [240, 159, 154, 128]      (4 raw byte tokens, zero <UNK>)
```

Because `self.vocab` initializes with `{i: bytes([i]) for i in range(256)}`, even characters never observed during `train()` encode cleanly without unknown tokens.

### Iterative Training (`train(text, vocab_size)`)

Starting from `ids = list(text.encode("utf-8"))`, execute up to `vocab_size - 256` rounds (stopping early if `len(ids) < 2`):

1. Count every adjacent pair `(ids[i], ids[i + 1])` via `get_pair_counts(ids)`.
2. Pick `best_pair` with the highest frequency (breaking ties deterministically).
3. Assign `new_id = 256 + step`, record `self.merges[best_pair] = new_id`, and set `self.vocab[new_id] = self.vocab[p0] + self.vocab[p1]`.
4. Replace all non-overlapping left-to-right occurrences via `ids = merge_pair(ids, best_pair, new_id)`.

The `vocab_size` hyperparameter balances sequence length against embedding memory ($V \times d_{\text{model}}$) and rare-token update sparsity.

### Worked Trace: Training & Non-Overlapping Merges

Consider overlapping runs like `[1, 1, 1]` with pair `(1, 1) -> 256`:

```text
i = 0: ids[0:2] == (1, 1)  ──► emit 256, advance i += 2 (skip index 1)
i = 2: one element left    ──► emit 1,   advance i += 1
Result: [256, 1]           (for [1, 1, 1, 1], result is [256, 256])
```

Tracing `train("aaabdaaabac", vocab_size=259)` (3 merges):

| Step | Current `ids` | Top Pair (Count) | `new_id` | `vocab[new_id]` |
| :--- | :--- | :--- | :--- | :--- |
| Init | `[97, 97, 97, 98, 100, 97, 97, 97, 98, 97, 99]` | `(97, 97)` (4) | `256` | `b"aa"` |
| 1 | `[256, 97, 98, 100, 256, 97, 98, 97, 99]` | `(256, 97)` (2) or `(97, 98)` (2) | `257` | `b"aaa"` (or `b"ab"`) |
| 2 | `[257, 98, 100, 257, 98, 97, 99]` | `(257, 98)` (2) | `258` | `b"aaab"` |
| Final | `[258, 100, 258, 97, 99]` | — | — | 11 bytes → 5 tokens |

### Encoding (`encode(text)`) — Lowest-Rank Priority

A common bug scans left-to-right and merges the *first* pair found in `self.merges`. That breaks the learned hierarchy because later merges depend on earlier composite tokens.

Suppose `self.merges` is `{(b, c): 256, (a, b): 257, (a, 256): 258}`, and we encode `"abc"`:

```text
Initial bytes: [a, b, c]
Present pairs in self.merges: (a, b) -> rank 257,  (b, c) -> rank 256 (LOWEST!)

Wrong (left-to-right):     [a, b, c] -> [257, c]       (misses (a, 256) -> 258!)
Right (lowest rank first): [a, b, c] -> [a, 256] -> [258]
```

At every step of `encode(text)`, compute `counts = get_pair_counts(ids)`, pick the pair minimizing `self.merges.get(pair, float("inf"))`, stop if no present pair exists in `self.merges`, and otherwise apply `merge_pair(ids, pair, self.merges[pair])`.

### Decoding (`decode(ids)`)

Concatenate `b"".join(self.vocab[i] for i in ids)` and decode via `.decode("utf-8", errors="replace")`. Using `errors="replace"` prevents streaming LLM generators from crashing with `UnicodeDecodeError` when an intermediate token splits a multi-byte UTF-8 character.

### Failure Modes & Edge Cases

- **`vocab_size < 256`:** Cannot shrink below the 256 base bytes — `train()` must raise `ValueError`.
- **Short corpus / empty input:** When `len(ids) < 2`, `get_pair_counts(ids)` returns `{}`; `train()` must stop cleanly without calling `min`/`max` on empty collections, and `encode("")` returns `[]`.
- **Overlapping triples (`[1, 1, 1]`):** Advance by `2` on match and `1` otherwise so merges never overlap (`[256, 1]`).
- **Greedy left-to-right encoding:** Merging by position instead of lowest rank in `self.merges` fails to emit learned composite tokens.
- **Production pre-tokenization note:** GPT-2/GPT-4 apply a regex pre-split before counting pairs so merges never cross word/punctuation boundaries; this lesson omits regex splitting to isolate core BPE cleanly.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 09-02
```

Open `work/09-02/bpe.py` and implement, in pure stdlib Python:

1. **`get_pair_counts(ids: list[int]) -> dict[tuple[int, int], int]`** — count every adjacent `(ids[i], ids[i + 1])` pair; return `{}` when `len(ids) < 2`.
2. **`merge_pair(ids: list[int], pair: tuple[int, int], new_id: int) -> list[int]`** — replace all non-overlapping left-to-right occurrences of `pair` with `new_id`.
3. **`BPETokenizer`:**
   - `train(self, text: str, vocab_size: int) -> None`: raise `ValueError` if `vocab_size < 256`; reset `merges`/`vocab` and learn up to `vocab_size - 256` merges.
   - `encode(self, text: str) -> list[int]`: repeatedly merge the present pair with the lowest rank in `self.merges`.
   - `decode(self, ids: list[int]) -> str`: join `self.vocab[i]` bytes and decode UTF-8 with `errors="replace"`.

Run the automated test suite & benchmark:
```bash
./learn test 09-02
./learn bench 09-02
```

---

## 4. Further Reading
- Andrej Karpathy, *Let's build the GPT Tokenizer* (`minbpe`) — deep walkthrough of byte-level BPE, regex splitting, and LLM tokenization quirks.
- Rico Sennrich, Barry Haddow & Alexandra Birch, *Neural Machine Translation of Rare Words with Subword Units* (ACL 2016) — introduced BPE subwords to neural language models.
- Alec Radford et al., *Language Models are Unsupervised Multitask Learners* (GPT-2, 2019), §2.2 — byte-level BPE eliminating `<UNK>`.
- Philip Gage, *A New Algorithm for Data Compression* (C Users Journal, 1994) — original BPE algorithm.
