# Lesson 09-03: Multi-Head Causal Self-Attention & Transformer Block

**Track:** `09-ai-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min

**Paired Paper:** [*Attention Is All You Need*](../../../papers/attention-is-all-you-need.md) (Vaswani et al., NeurIPS 2017)

---

## 1. Why This Matters

Modern Large Language Models (GPT, Claude, Gemini, Llama) share a remarkably compact core building block: a stack of **decoder-only Transformer blocks**. Once you strip away distributed training wrappers, a Transformer block is just matrix multiplications, `LayerNorm`, `GELU`, residual additions, and **Multi-Head Causal Self-Attention**.

Implementing it from scratch in pure Python exposes every tensor shape, scaling factor, causal masking invariant, and numerical stability requirement (`14-01`) with zero framework magic.

---

## 2. Core Mental Model

### Scaled Dot-Product Attention
Given matrices $Q, K, V \in \mathbb{R}^{T \times d_k}$:
$$\text{Attention}(Q, K, V) = \text{softmax}\left(\frac{Q K^\top}{\sqrt{d_k}} + M\right) V$$
- **Why divide by $\sqrt{d_k}$?** Dot products of $d_k$-dimensional unit-variance vectors grow with standard deviation $\sqrt{d_k}$; dividing keeps pre-softmax logits $O(1)$ so gradients don't vanish.
- **Causal Mask ($M$):** For autoregressive generation, set $M_{i,j} = -\infty$ for $j > i$. Token $i$ can attend only to positions $0 \le j \le i$—**zero future leakage**.

### Multi-Head Attention (`n_heads`, `d_head = d_model // n_heads`)
Instead of a single attention map, project $X \in \mathbb{R}^{T \times d_{\text{model}}}$ into $Q = X W_Q$, $K = X W_K$, $V = X W_V$, slice columns into `n_heads` subspaces of width `d_head`, run attention independently per head, concatenate horizontally back to `[T, d_model]`, and project through $W_O$.

### Pre-LN GPT-Style Transformer Block
Modern LLMs apply LayerNorm *before* each sublayer (more stable gradients than original Post-LN):
1. $H = X + \text{MHA}(\text{LayerNorm}(X))$
2. $Y = H + \text{FFN}(\text{LayerNorm}(H))$

where $\text{FFN}(z) = \text{GELU}(z W_1 + b_1) W_2 + b_2$ expands width from `d_model` to `4 * d_model` and projects back.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 09-03
```

Open `work/09-03/transformer.py` and implement:
1. Linear algebra & activations: `matmul(a, b)`, `transpose(a)`, `softmax_rows(x)`, `layer_norm(x, gamma, beta, eps=1e-5)`, `gelu(x)`, `sinusoidal_positional_encoding(seq_len, d_model)`
2. `scaled_dot_product_attention(q, k, v, causal=True) -> tuple[Matrix, Matrix]`
3. `MultiHeadAttention(d_model, n_heads, seed=0)` (`forward(x, causal=True) -> tuple[Matrix, list[Matrix]]`)
4. `FeedForward(d_model, d_ff=None, seed=0)` (`forward(x) -> Matrix`)
5. `TransformerBlock(d_model, n_heads, d_ff=None, seed=0)` (`forward(x, causal=True) -> Matrix`)

Run the automated test suite (includes causality non-leakage invariance, residual identity, and multi-block stability checks):
```bash
./learn test 09-03
```

---

## 4. Further Reading
- [Paper Distillation: Attention Is All You Need](../../../papers/attention-is-all-you-need.md)
- Andrej Karpathy, *Let's build GPT: from scratch, in code, spelled out* (`nanoGPT`)
- Vaswani et al., *Attention Is All You Need* (NeurIPS 2017)
