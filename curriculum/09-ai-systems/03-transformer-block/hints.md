# Hints for 09-03: Multi-Head Causal Self-Attention & Transformer Block

## Level 1 — Matrix Ops, LayerNorm & Sinusoidal Encoding
Validate shapes early and raise `ValueError` on mismatches:
- `matmul(a, b)`: require `len(a[0]) == len(b)` and non-empty matrices.
- `layer_norm(x, gamma, beta, eps)`: for each row `row` in `x`, compute `mean = sum(row) / d`, `var = sum((v - mean) ** 2 for v in row) / d`, `inv_std = 1.0 / math.sqrt(var + eps)`, and `gamma[j] * (row[j] - mean) * inv_std + beta[j]`.
- `sinusoidal_positional_encoding(seq_len, d_model)`: for position `pos` and dimension `i`:
  - `angle = pos / (10000 ** ((2 * (i // 2)) / d_model))`
  - `math.sin(angle)` for even `i`, `math.cos(angle)` for odd `i`.

## Level 2 — Scaled Dot-Product Attention & Causal Masking
In `scaled_dot_product_attention(q, k, v, causal=True)`:
- `d_k = len(q[0])`, `scale = 1.0 / math.sqrt(d_k)`.
- Compute `scores = matmul(q, transpose(k))`, scaled by `scale`.
- If `causal=True`: for `i` in `0..T-1` and `j` in `i+1..T-1`, set `scores[i][j] = -math.inf`.
- `weights = softmax_rows(scores)` (subtract row `max` from finite entries; any `-math.inf` entry becomes `0.0`).
- `output = matmul(weights, v)`. Return `(output, weights)`.

## Level 3 — Multi-Head Slicing & Pre-LN Residual Connections
In `MultiHeadAttention.forward(x, causal=True)`:
1. `q = matmul(x, self.w_q)`, `k = matmul(x, self.w_k)`, `v = matmul(x, self.w_v)`.
2. For head `h` in `range(self.n_heads)`, slice columns `start = h * d_head` to `end = (h + 1) * d_head` from each row of `q`, `k`, `v`.
3. Call `scaled_dot_product_attention(q_h, k_h, v_h, causal=causal)` -> `(out_h, w_h)`.
4. Concatenate `[out_h[t] for h in range(n_heads)]` for each token `t` to rebuild `[T, d_model]`, then multiply by `self.w_o`.

In `TransformerBlock.forward(x, causal=True)`:
- `ln1 = layer_norm(x, self.gamma1, self.beta1)`
- `attn_out, _ = self.attn.forward(ln1, causal=causal)`
- `h` = elementwise matrix addition of `x` and `attn_out` (e.g. `_add_matrices(x, attn_out)`)
- `ln2 = layer_norm(h, self.gamma2, self.beta2)`
- `ffn_out = self.ffn.forward(ln2)`
- Return the elementwise matrix addition of `h` and `ffn_out`.
