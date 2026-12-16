# Lesson 09-03: Multi-Head Causal Self-Attention & Transformer Block

**Track:** `09-ai-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min

**Paired Paper:** [*Attention Is All You Need*](../../../papers/attention-is-all-you-need.md) (Vaswani et al., NeurIPS 2017)

---

## 1. Why This Matters

Modern Large Language Models — GPT, Claude, Gemini, Llama — share a remarkably uniform architectural backbone: a stack of **decoder-only Transformer blocks**. Strip away distributed tensor parallelism, KV caches, and fused CUDA kernels, and each block reduces to five primitives: matrix multiplication, `LayerNorm`, `GELU`, residual additions, and **Multi-Head Causal Self-Attention**.

Understanding those primitives at the scalar-and-matrix level prevents expensive production bugs. A single off-by-one sign in the causal mask allows token $t$ to peek at token $t+1$ during training, yielding suspiciously low training loss that collapses into gibberish at autoregressive generation time. Forgetting the $1/\sqrt{d_k}$ scale factor drives attention logits into saturation where softmax gradients vanish. Subtracting the wrong axis in `softmax` or `layer_norm` silently scrambles cross-token probabilities, while omitting the row-wise max subtraction causes `math.exp()` to overflow on logits as modest as `1000.0` (a key numerical-stability principle from `14-01`).

Implementing the complete forward pass in pure Python exposes every matrix shape, head slicing invariant, causal non-leakage property, and stability safeguard with zero framework magic.

---

## 2. Core Mental Model

### Scaled Dot-Product Attention & Causal Masking

Given sequence length $T$, key/query width $d_k$, and value width $d_v$, let $Q, K \in \mathbb{R}^{T \times d_k}$ and $V \in \mathbb{R}^{T \times d_v}$. Scaled dot-product attention computes:

$$\text{Attention}(Q, K, V) = \text{softmax}\left(\frac{Q K^\top}{\sqrt{d_k}} + M\right) V$$

Tracking tensor shapes at every step makes bugs obvious:

```text
Q [T, d_k]  ×  K^T [d_k, T]  ──►  scores [T, T]  (÷ sqrt(d_k), + M)
                                       │
                                 softmax_rows
                                       ▼
                               weights [T, T]  ×  V [T, d_v]  ──►  out [T, d_v]
```

- **Why divide by $\sqrt{d_k}$?** If components of $q$ and $k$ are independent with zero mean and unit variance, their dot product $q \cdot k = \sum_{i=1}^{d_k} q_i k_i$ has variance $d_k$ and standard deviation $\sqrt{d_k}$. Without dividing by $\sqrt{d_k}$, large $d_k$ pushes logits to extreme magnitudes where softmax saturates toward one-hot vectors and gradients approach zero.
- **Causal Mask ($M$):** When `causal=True`, position $i$ may attend only to positions $0 \le j \le i$. Setting $M_{i,j} = -\infty$ for all $j > i$ guarantees $\exp(-\infty) = 0$ in `softmax_rows`, enforcing **strict zero future leakage**: changing any input token $x_{t'}$ for $t' > t$ cannot alter the output at position $t$ by even a single ULP.

### Multi-Head Self-Attention (`MultiHeadAttention`)

A single attention map forces a token to average over one weighting distribution per layer. Multi-head attention splits `d_model` into `n_heads` subspaces of width `d_head = d_model // n_heads` so separate heads can simultaneously track syntax, positional offsets, and semantic coreference:

```text
x [T, d_model]
  ├──► Q = x W_q  [T, d_model] ──slice columns──► Q_h [T, d_head]  (h = 0..n_heads-1)
  ├──► K = x W_k  [T, d_model] ──slice columns──► K_h [T, d_head]
  └──► V = x W_v  [T, d_model] ──slice columns──► V_h [T, d_head]
                                                         │
       out_h [T, d_head], w_h [T, T] ◄── scaled_dot_product_attention(Q_h, K_h, V_h)
                 │
       concat horizontally ──► [T, d_model] × W_o [d_model, d_model] ──► output [T, d_model]
```

Each head $h$ slices columns `[h * d_head : (h + 1) * d_head]` from $Q, K, V$, runs attention independently (scaling by $\sqrt{d_{\text{head}}}$), concatenates all head outputs back to `[T, d_model]`, and mixes across heads via $W_o$.

### Pre-LN Transformer Block, `LayerNorm`, `GELU` & Positional Encoding

The original 2017 Transformer placed `LayerNorm` *after* residual addition (Post-LN), which often required careful learning-rate warmup to avoid gradient blow-up near the output. Modern GPT-style architectures use **Pre-LN**, normalizing *before* each sublayer so the residual path flows unattenuated from input to output:

```text
x [T, d_model]
  │───────────────────────────┐
  ▼                           │ (residual skip)
layer_norm(x, gamma1, beta1)  │
  ▼                           │
attn.forward(..., causal)     │
  ▼                           │
  + ◄─────────────────────────┘  ──► h [T, d_model]
  │───────────────────────────┐
  ▼                           │ (residual skip)
layer_norm(h, gamma2, beta2)  │
  ▼                           │
ffn.forward(...)              │  GELU(z W1 + b1) W2 + b2  ([T, d_model] -> [T, d_ff] -> [T, d_model])
  ▼                           │
  + ◄─────────────────────────┘  ──► y [T, d_model]
```

Notice an elegant architectural invariant: if `attn.w_o`, `ffn.w2`, and `ffn.b2` are zeroed out, both sublayers contribute zero and the block collapses to the exact identity `y == x` — which is why deep residual networks remain trainable.

Supporting primitives:
- **Per-token `layer_norm(x, gamma, beta, eps=1e-5)`:** Normalizes **across features within each token row** (never across the sequence dimension, which would leak future tokens!): $\mu = \frac{1}{d}\sum_j x_j$, $\sigma^2 = \frac{1}{d}\sum_j (x_j - \mu)^2$, $\hat{x}_j = \frac{x_j - \mu}{\sqrt{\sigma^2 + \epsilon}}$, then $y_j = \gamma_j \hat{x}_j + \beta_j$.
- **Exact `gelu(x)`:** $\text{GELU}(x) = 0.5 \cdot x \cdot (1 + \operatorname{erf}(x / \sqrt{2}))$, smooth everywhere and slightly negative for small negative inputs (`gelu(0)=0`, `gelu(1)≈0.841345`).
- **`sinusoidal_positional_encoding(seq_len, d_model)`:** Since self-attention is permutation-equivariant without position signals, row `pos` uses $PE(\text{pos}, 2k) = \sin(\text{pos} / 10000^{2k/d_{\text{model}}})$ for even indices and $\cos(\text{pos} / 10000^{2k/d_{\text{model}}})$ for odd indices (note $2k = 2 \cdot (i // 2)$).

### Failure Modes & Edge Cases

- **Softmax overflow / `-inf` handling:** Subtracting `row_max = max(row)` before `math.exp` keeps exponents $\le 0$; if a masked entry is `-math.inf`, subtracting a finite `row_max` keeps `-math.inf`, and `math.exp(-math.inf) == 0.0` cleanly. (Skip `-math.inf` or handle all-`-inf` rows safely; for causal attention, column `0` is always unmasked so at least one finite entry exists.)
- **Dimension validation:** `matmul(a, b)` must raise `ValueError` on empty matrices or inner dimension mismatch (`len(a[0]) != len(b)`). `scaled_dot_product_attention` must raise `ValueError` when `d_k == 0` (`len(q[0]) == 0`) or shapes mismatch.
- **Degenerate `LayerNorm`:** Raise `ValueError` if `eps < 0`, or if `variance + eps <= 0` (e.g., constant row `[2.0, 2.0]` with `eps=0.0`, which would divide by zero).
- **Divisibility & positive dims:** `MultiHeadAttention` must reject non-positive `d_model` / `n_heads` or `d_model % n_heads != 0`; `FeedForward` and `TransformerBlock` must reject non-positive `d_model` or `d_ff` (default `d_ff = 4 * d_model`).
- **Normalizing across the wrong axis:** Applying LayerNorm down columns (across tokens) breaks causality; always normalize independently per row.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 09-03
```

Open `work/09-03/transformer.py` and implement, in pure stdlib Python:

1. **Linear algebra & primitives:**
   - `matmul(a, b) -> Matrix` and `transpose(a) -> Matrix` (raise `ValueError` on incompatible shapes).
   - `softmax_rows(x) -> Matrix` — numerically stable row-wise softmax supporting `-math.inf` entries.
   - `layer_norm(x, gamma, beta, eps=1e-5) -> Matrix` — per-row mean/variance normalization + affine scale/shift (`ValueError` on `eps < 0` or zero denominator).
   - `gelu(x) -> float` — exact `0.5 * x * (1.0 + math.erf(x / math.sqrt(2.0)))`.
   - `sinusoidal_positional_encoding(seq_len, d_model) -> Matrix`.
2. **`scaled_dot_product_attention(q, k, v, causal=True) -> tuple[Matrix, Matrix]`** — return `(output, attention_weights)`, enforcing `ValueError` on `d_k == 0` and masking `j > i` with `-math.inf` when `causal=True`.
3. **`MultiHeadAttention.forward(x, causal=True) -> tuple[Matrix, list[Matrix]]`** — project `Q, K, V`, slice into `n_heads` chunks of `d_head`, run attention per head, concatenate, project via `w_o`, and return `(output, head_weights)`.
4. **`FeedForward.forward(x) -> Matrix`** — compute `GELU(x W1 + b1) W2 + b2` row-wise.
5. **`TransformerBlock.forward(x, causal=True) -> Matrix`** — Pre-LN Attention + residual, followed by Pre-LN FFN + residual.

Run the automated test suite (verifying exact numerical outputs, causal non-leakage across stacked blocks, residual identity, and head slicing):
```bash
./learn test 09-03
```

---

## 4. Further Reading
- [Paper Distillation: Attention Is All You Need](../../../papers/attention-is-all-you-need.md)
- [Paper Distillation: FlashAttention](../../../papers/flashattention.md) — why standard $O(T^2)$ materialized attention matrices hit GPU HBM bandwidth walls and how tiled online softmax avoids them.
- Andrej Karpathy, *Let's build GPT: from scratch, in code, spelled out* (`nanoGPT`) — full decoder-only Transformer walk-through.
- Ruibin Xiong et al., *On Layer Normalization in the Transformer Architecture* (ICML 2020) — formal analysis of Pre-LN vs. Post-LN gradient flow.
