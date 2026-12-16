# Lesson 09-04: Training Loops, AdamW & Tiny Language Model

**Track:** `09-ai-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min

> Reference: Builds on the forward-only Transformer block from 09-03 and the autograd engine from 09-01. Full Transformer backward is out of scope here (see §2).

---

## 1. Why This Matters

A forward pass you cannot train is only half a model. Production LLM training runs — GPT-3, Chinchilla, Llama — depend on an outer optimization loop built from four mechanisms: numerically stable cross-entropy loss, global L2 gradient clipping, a cosine learning-rate schedule with linear warmup, and **AdamW** with decoupled weight decay.

Get any single piece wrong and training fails silently. Exponentiating raw logits overflows `float64` past `~709.78`, turning loss into `NaN` on step one. Omitting warmup blasts randomly initialized weights with noisy early Adam steps before second-moment estimates stabilize. Folding L2 weight decay into the gradient lets Adam's adaptive denominator $\sqrt{\hat{v}}$ shrink decay unevenly on high-gradient parameters. And skipping gradient clipping lets a single outlier batch destabilize the entire run.

Implementing this loop over flat Python parameter lists makes every mathematical detail and checkpoint-state invariant transparent.

---

## 2. Core Mental Model

### End-to-End Training Dataflow

```text
  contexts [B, context_len], targets [B]
         │
         ▼
  TinyLM.loss_and_grads ──► h = mean(E[tok]) ──► logits = W·h + b
         │                                              │
         │                                softmax_cross_entropy
         │                                              ▼
         │                 dlogits = (softmax(logits) - onehot(t)) / B
         │                                              │
         ▼                                              ▼
  flat grads [dE | dW | db]  ◄── analytic chain rule (outer prod + scatter-add)
         │
         ▼
  clip_grad_norm(grads, max_grad_norm)
         │
         ▼
  AdamW.step(params, clipped_grads, lr=schedule.lr_at(step)) ──► TinyLM.set_params
```

### Numerically Stable Softmax Cross-Entropy

For a batch of $N$ rows, each row $x \in \mathbb{R}^V$ with target $t \in \{0, \dots, V-1\}$ has loss $L_{\text{row}} = -\log \frac{\exp(x_t)}{\sum_v \exp(x_v)}$. Subtracting $m = \max_v x_v$ preserves softmax while bounding $\exp(x_v - m) \le 1$:

$$L_{\text{row}} = -(x_t - m) + \log \left(\sum_{v=0}^{V-1} \exp(x_v - m)\right), \qquad \frac{\partial L}{\partial x_v} = \frac{\text{softmax}(x)_v - \mathbf{1}[v = t]}{N}$$

Returning `grads` already divided by $N$ means downstream layers differentiate directly against `dlogits` without repeating batch scaling.

### AdamW: Decoupled Weight Decay & Bias Correction

Standard L2 regularization adds $\lambda p$ into $g$, which Adam then scales down by $\sqrt{\hat{v}_t} + \epsilon$. **AdamW** (Loshchilov & Hutter, 2019) decouples decay directly onto parameters so every weight shrinks by the same proportion $\eta \cdot \lambda$ per step:

1. Increment `t += 1` (lazily allocate `m = [0.0]*n`, `v = [0.0]*n` on the first call).
2. **Decoupled decay first:** `p[i] -= lr_eff * weight_decay * p[i]` (`lr_eff = self.lr if lr is None else lr`).
3. **Moments:** `m[i] = b1 * m[i] + (1 - b1) * g[i]`, `v[i] = b2 * v[i] + (1 - b2) * g[i] ** 2`.
4. **Bias correction & update:** $\hat{m}_i = \frac{m_i}{1 - \beta_1^t}$, $\hat{v}_i = \frac{v_i}{1 - \beta_2^t}$, `p[i] -= lr_eff * mhat / (math.sqrt(vhat) + self.eps)`.

Worked hand check (`p=1.0`, `g=0.1`, `lr=0.1`, `wd=0.01`, `betas=(0.9, 0.999)`, `eps=1e-8`, `t=1`):
- Decay first: `p = 1.0 - 0.1 * 0.01 * 1.0 = 0.999`.
- `m = 0.01`, `mhat = 0.1`; `v = 1e-5`, `vhat = 0.01`, `sqrt(vhat) = 0.1`.
- Update: `p = 0.999 - 0.1 * 0.1 / (0.1 + 1e-8) ≈ 0.899`.

### Global L2 Clipping & Cosine Schedule

`clip_grad_norm(grads, max_norm)` computes the global L2 norm $\|g\|_2$ using `math.hypot(*grads)` (avoiding `float64` overflow when entries reach `1e200`), scales a **copy** of `grads` by $\text{max\_norm} / \|g\|_2$ when $\|g\|_2 > \text{max\_norm}$, and returns `(clipped_copy, original_norm)`.

`CosineSchedule` maps 0-based `step` across three regions:
- **Linear warmup** (`step < warmup_steps`): `lr_max * (step + 1) / warmup_steps`.
- **Cosine decay** (`warmup_steps <= step < total_steps`): `lr_min + 0.5 * (lr_max - lr_min) * (1 + math.cos(math.pi * (step - warmup_steps) / (total_steps - warmup_steps)))`.
- **Floor** (`step >= total_steps`): `lr_min`.

### TinyLM Analytic Backward & Flat Parameter Contract

`TinyLM` computes $h = \frac{1}{C}\sum_{c=0}^{C-1} E[\text{ctx}_c]$ and `logits = W @ h + b`. Parameters pack row-major as `[E (V*d) | W (V*d) | b (V)]`. Given `dlogits[n][v]` from `softmax_cross_entropy`:
- `dW[v][k] += dlogits[n][v] * h[k]`, `db[v] += dlogits[n][v]`.
- `dh[k] = sum_v W[v][k] * dlogits[n][v]`.
- For **every occurrence** `tok` in `contexts[n]`: `dE[tok][k] += dh[k] / context_len`.

Full Transformer backward from 09-03 is out of scope here so every derivative in `TinyLM` can be finite-difference verified cleanly.

### Failure Modes & Edge Cases

- **`bool` targets/tokens:** Reject `isinstance(t, bool)` (since `bool` subclasses `int` in Python), out-of-range indices, ragged logit rows, and empty inputs (`ValueError`).
- **`clip_grad_norm` overflow:** Computing `sum(g*g)` overflows on `[1e200]`; `math.hypot(*grads)` prevents `inf`.
- **Repeated tokens in context:** Overwriting `dE[tok]` instead of `+=` drops gradients on duplicate tokens like `[4, 4, 5, 6]`.
- **Empty `params` in `AdamW`:** Calling `step([], [])` still increments `t` and locks expected size to `0`; later calls with non-empty `params` must raise `ValueError`.
- **Uneven final batch:** `Trainer.train` must return **example-weighted** epoch loss (`sum(loss * batch_len) / len(data)`), not an unweighted average over batches.
- **Checkpoint validation:** `load_checkpoint` must verify `vocab_size`, `d_model`, `context_len`, and parameter length (`ValueError`) while letting missing paths raise `FileNotFoundError`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 09-04
```

Open `work/09-04/training.py` and implement:

1. **`softmax_cross_entropy(logits, targets)`** — shift-by-max cross-entropy returning `(mean_loss, grads)` with full input validation.
2. **`clip_grad_norm(grads, max_norm)`** — overflow-safe global L2 clipping returning `(clipped_copy, original_norm)`.
3. **`CosineSchedule.lr_at(step)`** — raise `ValueError` for `step < 0`; warmup, cosine decay, and `lr_min` floor.
4. **`AdamW` (`step`, `state_dict`, `load_state_dict`)** — in-place update with lazy `m`/`v`, decoupled decay first, bias correction, size validation, and defensive state restore.
5. **`TinyLM` (`get_params`, `set_params`, `logits`, `loss_and_grads`)** — copy-safe `[E | W | b]` packing, context validation, forward logits, and analytic gradients.
6. **`Trainer` (`train_step`, `train`)** — `loss_and_grads` → `clip_grad_norm` → `AdamW.step` with `schedule.lr_at(step)`; per-epoch shuffle via `random.Random(seed + epoch)`, continuous global step counter, and example-weighted epoch losses.
7. **`save_checkpoint` / `load_checkpoint`** — JSON checkpointing with `mkdir(parents=True, exist_ok=True)` on save and architecture/length validation on load.

Run the automated test suite:
```bash
./learn test 09-04
```

---

## 4. Further Reading
- Ilya Loshchilov & Frank Hutter, *Decoupled Weight Decay Regularization* (ICLR 2019) — original AdamW paper.
- Diederik P. Kingma & Jimmy Ba, *Adam: A Method for Stochastic Optimization* (ICLR 2015).
- [Paper Distillation: Chinchilla Scaling Laws](../../../papers/scaling-laws-chinchilla.md) — matching cosine decay `total_steps` to token budgets.
- [Paper Distillation: Floating-Point Arithmetic](../../../papers/floating-point-arithmetic.md) — numerical intuition behind max-shifted softmax and `hypot` norm scaling.
