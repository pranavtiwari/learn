# Paper Distillation: *Attention Is All You Need*

**Authors:** Ashish Vaswani et al. (*NeurIPS*, 2017)  
**Paired Lessons:** `09-03` (Transformer from Scratch), `09-05` (KV-Cache Inference)

---

## 1. The Core Breakthrough

Before 2017, sequence models (RNNs/LSTMs) processed tokens **sequentially** ($h_t = f(h_{t-1}, x_t)$):
- Training couldn't parallelize across sequence length $T$.
- Long-range dependencies degraded across dozens of sequential steps.

The Transformer throws away recurrence completely and connects *all* positions in $O(1)$ sequential steps using **Scaled Dot-Product Self-Attention**:
$$\text{Attention}(Q, K, V) = \text{softmax}\left(\frac{QK^\top}{\sqrt{d_k}} + M\right) V$$

---

## 2. Why Every Piece Exists

- **Query ($Q$), Key ($K$), Value ($V$):** Each token emits a query ("what am I looking for?"), a key ("what do I contain?"), and a value ("what information do I pass forward if matched?").
- **Why divide by $\sqrt{d_k}$?** If $q, k \sim \mathcal{N}(0, 1)$, their dot product has variance $d_k$. Without scaling, large dot products push `softmax` into saturated regions with near-zero gradients!
- **Causal Mask ($M$):** For autoregressive language modeling (GPT-style), set upper-triangular entries $M_{i,j} = -\infty$ for $j > i$ so token $i$ cannot cheat by attending to future tokens.
- **Multi-Head Attention:** Splitting $d_{\text{model}}$ into $h$ heads lets the model simultaneously attend to syntax, coreference, and positional offsets in different subspaces.
- **Residual Connections + LayerNorm:** Keep gradient magnitudes healthy across dozens of stacked blocks.

---

## 3. Systems & Inference Implications (Why `09-05` Matters)

- **Training is compute-bound (prefill):** All $T$ tokens are multiplied in parallel ($O(T^2 d)$ FLOPs).
- **Autoregressive generation is memory-bandwidth-bound:** Generating 1 token at step $t$ only needs the new $q_t$, while reusing all previous $K_{1..t-1}, V_{1..t-1}$. Caching them (**KV Cache**) turns $O(T^2)$ per-token work into $O(T)$—making GPU HBM bandwidth the primary bottleneck!
