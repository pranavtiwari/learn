# Lesson 09-05: LLM Inference: KV Cache, Sampling & INT8 Quantization

**Track:** `09-ai-systems` | **Difficulty:** L4 (Staff / Principal) | **Language:** Python | **Est. Time:** 105 min

> Reference: Builds on 09-03 (Transformer block) and 14-01; see [Attention Is All You Need](../../../papers/attention-is-all-you-need.md) and [FlashAttention](../../../papers/flashattention.md) distillations.

---

## 1. Why This Matters

Naive autoregressive decoding recomputes attention over the whole prefix at every step: positions `0..T-1` redo the K/V projections for tokens already processed, making each new token cost `O(T)` attention work on top of `O(T)` re-projection of *old* tokens — `O(T^2)` total for a `T`-token generation, dominated by redundant work. A **KV cache** stores each position's projected `k`/`v` once, so a step only projects the *new* token: `O(T)` attention per step with no recomputation, at the price of `O(T·d)` memory.

Getting tokens out also needs care: greedy argmax is degenerate, so production systems use **temperature + top-k/top-p sampling** — deterministically, given a seeded RNG. And at serving scale, weights are **INT8-quantized**: 4× smaller, faster matmuls, at the cost of a bounded, provable error. This lesson builds all three and *proves* the cached path matches the naive one logit-for-logit.

---

## 2. Core Mental Model

### 2.1 Cached vs uncached decoding (parity contract)

```text
uncached: for position i, recompute q/k/v for 0..i, attend causally, project
cached:   step(t): e=embed[t]; k=Wk·e, v=Wv·e appended ONCE; q=Wq·e attends
          over the cache; out=Wo·attn; logits = embed · out   (tied head)
```

`decode_uncached` is the reference; `CachedDecoder.step` must match its per-position logits to floating-point associativity (tests use `places=9`). Causality: changing token `j` must not change logits at positions `< j`. `reset()` clears the cache.

### 2.2 Sampling

```text
temperature=0  -> greedy argmax (lowest index on ties), top-k/top-p ignored
scaled = logits / T
top-k: keep k highest scaled logits (ties by index)
top-p: smallest set, by descending prob, whose cumulative mass >= p
draw:  rng.random() against renormalized probabilities over kept indices
```

`top_k=1` ≡ argmax. Validation: non-empty finite logits, `T >= 0`, `top_k > 0`, `top_p in (0,1]` — violations raise `ValueError`.

### 2.3 Symmetric per-row INT8 quantization

```text
scale_i = max|row_i| / 127        (1.0 for an all-zero row)
q_ij    = clamp(round_half_away(x_ij / scale_i), -127, 127)
|x - deq(x)| <= scale_i / 2       per element
|matvec err_i| <= (scale_i/2) * Σ_j |v_j|
```

`quantized_matvec` dequantizes on the fly and must equal `matvec(dequantize(q, scales), v)` exactly.

### 2.4 Failure modes & edge cases

Empty/ragged/non-finite matrices, shape mismatches (projections must be `d×d`, `embed` is `vocab×d`), out-of-range token ids, dim-mismatched cache appends, cache FIFO eviction at capacity (oldest evicted — note eviction intentionally breaks parity, so `generate_cached` sizes the cache to the full output), and out-of-range INT8 values/scales all raise `ValueError`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 09-05
```

Open `work/09-05/inference.py` and implement:

1. **Basics:** `softmax(logits) -> list[float]` (stable), `matvec(matrix, vec) -> list[float]`, `sample_token(logits, temperature=1.0, top_k=None, top_p=None, rng=None) -> int` per §2.2.
2. **Cache & attention:** `KVCache(capacity, dim)` with `append(key, value) -> int` (position), `keys()`, `values()`, `__len__`; `attention_step(query, keys, values) -> (output, weights)` with `1/sqrt(d)` scaling.
3. **Decoders:** `CachedDecoder(embed, Wq, Wk, Wv, Wo, max_len=128)` with `reset()`, `step(token_id) -> logits`, `cache_len`; `decode_uncached(tokens, embed, Wq, Wk, Wv, Wo) -> list[list[float]]`; `generate_cached(embed, Wq, Wk, Wv, Wo, prompt, max_new_tokens, temperature=1.0, top_k=None, top_p=None, seed=0) -> list[int]`.
4. **Quantization:** `quantize_symmetric_int8(matrix) -> (q, scales)`, `dequantize_int8(q, scales) -> matrix`, `quantized_matvec(q, scales, vec) -> list[float]` per §2.3.

Run the automated test suite:

```bash
./learn test 09-05
```

---

## 4. Further Reading

- Vaswani et al., *"Attention Is All You Need"* (NeurIPS '17) — scaled dot-product attention and causality.
- Holtzman et al., *"The Curious Case of Neural Text Degeneration"* (ICLR '20) — nucleus (top-p) sampling.
- Jacob et al., *"Quantization and Training of Neural Networks for Efficient Integer-Arithmetic-Only Inference"* (CVPR '18) — symmetric quantization error bounds.
- Keller Jordan / Andrej Karpathy LLM inference notes — KV-cache memory/compute trade-offs in practice.
