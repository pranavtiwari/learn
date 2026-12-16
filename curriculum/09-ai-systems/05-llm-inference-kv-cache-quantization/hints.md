# Hints for 09-05: LLM Inference: KV Cache, Sampling & INT8 Quantization

## Level 1 — Mental Model: project once, attend many times

In the naive decoder every position re-projects *all* previous tokens into k/v. The cache stores each token's k/v the first (and only) time it is seen; a new step projects only the new token and attends over the stored rows. Parity is therefore a statement about *reuse*, not a different algorithm: `CachedDecoder.step` must compute exactly what `decode_uncached` computes for that prefix, including causal masking (position *i* attends to `0..i` only).

### Sub-check

If changing token 5 changes logits at position 3, your cache step is leaking future information (or `decode_uncached` is masking in the wrong direction).

## Level 2 — Algorithm: sampling pipeline order matters

Apply operations in this order: validate → greedy shortcut if `temperature == 0` (argmax, lowest index on ties) → scale logits by `1/T` → top-k restriction (by scaled logit, ties by index) → top-p nucleus over the *full* softmax probabilities restricted to the kept set (smallest descending set reaching cumulative mass `p`, always including the crossing token) → renormalize over kept indices only → draw `rng.random()` cumulatively in index order. For INT8: per-row `scale = max|row|/127` (scale `1.0` for zero rows), round half away from zero (Python's `round` is banker's rounding — implement it manually), clamp to `[-127, 127]`.

### Bounds to self-test

Per element `|x - deq(x)| <= scale/2`; per matvec output `|err_i| <= (scale_i/2)·Σ|v_j|`. If your errors exceed these, the scale or rounding is wrong.

## Level 3 — Concrete pitfalls: stability and eviction

Subtract the max before exponentiating in softmax, or large logits overflow to `inf`. In the cache, FIFO eviction (`pop(0)` past capacity) deliberately breaks prefix parity for over-long sequences — `generate_cached` must size the cache to `len(prompt)+max_new_tokens` so generation never evicts. When comparing cached vs uncached logits, compare *every* position, not just the last: a bug that appends k/v *after* attending passes the last-position test for some prompts but fails mid-sequence. Finally, `top_k=1` must reduce to argmax *including tie-breaking by lowest index* — sort with key `(-logit, index)`.
