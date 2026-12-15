# Paper Distillation: *Scaling Laws & Training Compute-Optimal LLMs (Chinchilla)*

**Authors:** Jared Kaplan et al. (OpenAI, 2020) & Jordan Hoffmann et al. (DeepMind, 2022) | **Difficulty:** L3 (Systems Engineer)  
**Paired Lessons:** `09-04` (Training Loops, AdamW & Tiny LM), [`09-03`](../curriculum/09-ai-systems/03-transformer-block/README.md)

---

## 1. The Core Problem

Training frontier language models costs tens of millions of dollars in GPU-hours. Given a fixed compute budget $C$ (FLOPs), **how big a model ($N$ parameters) should you train, and on how many tokens ($D$)?**

Kaplan et al. (2020) revealed smooth power-law predictability across orders of magnitude, initially suggesting scaling $N$ much faster than $D$. Hoffmann et al. (**Chinchilla**, 2022) re-tested learning-rate schedules across budgets and discovered most LLMs were massively **under-trained**!

---

## 2. Key Mechanisms & Trade-offs

- **The Compute Law ($C \approx 6 N D$):**
  - Forward pass costs $\sim 2N$ FLOPs per token; backward pass costs $\sim 4N$ FLOPs per token → **$\approx 6ND$ total training FLOPs**.
- **Smooth Power-Law Loss Scaling:**
  - Pretraining cross-entropy loss follows a predictable power law in parameters $N$, data $D$, and compute $C$ before hitting irreducible text entropy:
    $$L(N, D) = E + \frac{A}{N^\alpha} + \frac{B}{D^\beta}$$
- **Chinchilla Compute-Optimal Rule ($N \propto D$, roughly `~20 tokens per parameter`):**
  - For a fixed training FLOP budget, $N$ and $D$ should scale **equally**!
  - **Proof by Example:** 70B-parameter **Chinchilla** trained on 1.4T tokens outperformed 280B-parameter Gopher trained on 300B tokens using the **exact same training compute**—while also being **4x cheaper to serve at inference time**!
- **Inference-Optimal Over-Training (Llama 3 Reality):**
  - Chinchilla optimizes *training* FLOPs only. If you serve a model to billions of users, training a *smaller* model (e.g., 8B) far past 20x tokens (e.g., 15T tokens!) slashes ongoing serving costs!

---

## 3. Production Failure Modes & Subtle Gotchas

- **Wrong Learning-Rate Cosine Horizon:** Kaplan kept the cosine decay horizon fixed instead of tuning decay length to each token budget $D$, skewing the apparent optimal ratio!
- **Data Quality & Deduplication Ceilings:** Repeating low-quality or duplicated tokens breaks the power law early—scaling tokens only works if data diversity scales too.

---

## 4. Engineer's Takeaway
> Pretraining loss obeys predictable power laws in compute ($C \approx 6ND$): balance model size and tokens (~20:1) for training optimality, or **intentionally over-train smaller models** when inference serving dominates total cost.
