# Paper Distillation: *FlashAttention: Fast and Memory-Efficient Exact Attention with IO-Awareness*

**Authors:** Tri Dao, Daniel Y. Fu, Stefano Ermon, Atri Rudra & Christopher Ré (*NeurIPS*, 2022) | **Difficulty:** L4 (Staff / Principal)  
**Paired Lessons:** [`09-03`](../curriculum/09-ai-systems/03-transformer-block/README.md), `09-05` (KV-Cache Inference), `12-03` (GPU Roofline & Memory Hierarchy)

---

## 1. The Core Problem

Standard self-attention materializes the full $N \times N$ score matrix $S = QK^\top / \sqrt{d_k}$ and attention probability matrix $P = \text{softmax}(S)$ in GPU **High-Bandwidth Memory (HBM)**:
1. **Memory Explosion:** $O(N^2)$ memory limits context length (a 32k sequence in fp16 needs gigabytes *just* for one head's $P$ matrix).
2. **HBM Bandwidth Bottleneck (The Real Killer!):** On modern GPUs (e.g., A100/H100), on-chip **SRAM** is ~10–15x faster than **HBM** (`~19 TB/s` vs `~2 TB/s`), yet tiny (~20 MB total). Reading/writing $N \times N$ matrices back and forth to HBM leaves GPU Tensor Cores sitting idle!

---

## 2. Key Mechanisms & Trade-offs

- **IO-Aware Tiling (Compute in Fast On-Chip SRAM):**
  - Load small blocks of $Q$, $K$, and $V$ from slow HBM into fast on-chip SRAM.
  - Compute attention **tile by tile** inside SRAM, accumulating directly into the output $O$—**never writing the huge $N \times N$ matrices $S$ or $P$ to HBM at all!**
- **Online Softmax Rescaling (Exact, Not Approximate!):**
  - Wait—`softmax` divides by $\sum_j e^{s_j}$ across the *entire* row! How can you compute it tile-by-tile without seeing the whole row first?
  - Track two tiny per-row running scalars per tile: the running max $m$ and running normalizer $\ell$. When a new tile arrives with a larger local max $m_{\text{new}}$, **rescale** the previous partial sum and output accumulator by $e^{m_{\text{old}} - m_{\text{new}}}$!
  - Result: **mathematically exact** attention with **$O(N)$ memory** (linear in sequence length!) and **2x–4x wall-clock speedup**.
- **Activation Recomputation on Backward:** Don't store $P$ for backprop; store only $(O, m, \ell)$ and recompute tiles in SRAM during backward—faster than reading $P$ from HBM!

---

## 3. Production Failure Modes & Subtle Gotchas

- **Counting FLOPs Instead of Memory Traffic:** FlashAttention actually performs *more* total FLOPs (due to recomputation), yet runs **3x faster**—classic roofline lesson: optimize **bytes moved to/from HBM**, not raw FLOPs!
- **Non-Standard Attention Masks:** Custom sparse masks or weird biases that don't fuse cleanly into the CUDA tile kernel fall back to slow $O(N^2)$ PyTorch eager attention.

---

## 4. Engineer's Takeaway
> Modern GPU kernels are **memory-bandwidth bound**: tiling algorithms to keep intermediate state in fast on-chip **SRAM** (like FlashAttention's online softmax) beats naive HBM round-trips even when it does extra compute.
