# Lesson 09-04: Training Loops, AdamW & Tiny Language Model

**Track:** `09-ai-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min

> Reference: Builds on the forward-only Transformer block from 09-03 and the autograd engine from 09-01. Full Transformer backward is out of scope here (see §2).

---

## 1. Why This Matters

A forward pass you cannot train is a demo, not a model. Production LLM training (GPT-3, Llama) is an outer loop around four unglamorous mechanisms: a numerically stable loss, gradient clipping, a learning-rate schedule with warmup, and AdamW. Get any one wrong and training silently diverges, plateaus, or memorizes via weight decay leaking into the gradient. This lesson makes each mechanism explicit over flat Python lists — the same math `torch.optim.AdamW` runs, with nowhere to hide.

---

## 2. Core Mental Model

### The training loop

```text
 contexts, targets
        |
        v
 TinyLM.logits ----> softmax_cross_entropy ----> mean loss L
        ^                        |
        |                        v  dlogits = (softmax - onehot)/N
        |              manual backprop (Sec. below)
        |                        |
        |                        v  flat grads [E | W | b]
        |              clip_grad_norm (global L2)
        |                        |
        |                        v
        +---- set_params <-- AdamW.step(lr = schedule.lr_at(step))
```

### Numerically stable cross-entropy

For logits `x` and target `t`, `L = -log softmax(x)[t]`. Exponentiating raw logits (`exp(1000)`) overflows, so subtract the row max `m` first — softmax is shift-invariant:

```text
L_row = -(x[t] - m) + log( sum_v exp(x[v] - m) )
grad  = (softmax(x) - onehot(t)) / N          # N = number of rows (mean loss)
```

### AdamW: decoupled decay + bias correction

Adam keeps exponential moving averages of gradients `m` (first moment) and squared gradients `v` (second moment). Early steps are biased toward zero, so correct them: `mhat = m/(1-b1^t)`, `vhat = v/(1-b2^t)`. **AdamW** (Loshchilov & Hutter) differs from Adam-with-L2 in one crucial way: weight decay is applied *directly to the parameter*, `p -= lr*wd*p`, **before** the moment update and never added to the gradient. Folding decay into `g` lets Adam's adaptive scaling shrink it unpredictably; decoupling makes decay strength predictable per-parameter.

### Gradient clipping and cosine schedule

Clip by *global* norm over the whole flat gradient: if `||g|| > max_norm`, scale every entry by `max_norm/||g||` (return the original norm too). The schedule warms up linearly (`lr_max*(step+1)/warmup`), then decays cosinely from `lr_max` to `lr_min` as `lr_min + 0.5*(lr_max-lr_min)*(1+cos(pi*progress))`, and stays at `lr_min` past `total_steps`.

### TinyLM backward (hand-derived, finite-difference verified)

`h = mean(E[token])`, `logits = W·h + b`. With `dlogits = (softmax-onehot)/N` already carrying the `/N`:

- `dW[v] += dlogits[v] * h` (outer product), `db[v] += dlogits[v]`
- `dh = Wᵀ · dlogits`, then scatter-add `dh/context_len` into `dE[token]` **per occurrence** (repeated tokens accumulate)

Flat layout is the contract everywhere: `E` row-major (`V*d`), then `W` row-major (`V*d`), then `b` (`V`). **Out of scope:** differentiating through attention/MLP from 09-03's forward block — that is the stretch goal once this loop is verified.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 09-04
```

Open `work/09-04/training.py` and implement:

1. `softmax_cross_entropy(logits, targets) -> (mean_loss, grads)` — stable, `ValueError` on empty/mismatched/ragged/out-of-range input.
2. `clip_grad_norm(grads, max_norm) -> (clipped_copy, original_norm)` — `ValueError` if `max_norm <= 0`.
3. `CosineSchedule(lr_max, lr_min, warmup_steps, total_steps).lr_at(step)` — validated in `__init__` (starter done); warmup then cosine, beyond total -> `lr_min`.
4. `AdamW.step(params, grads, lr=None)` in place — lazy zero `m`/`v`, `t += 1`, decoupled decay first, bias correction; `state_dict()`/`load_state_dict()` for checkpoints.
5. `TinyLM(vocab_size, d_model=16, context_len=4, seed=0)` — `E`, `W` from `Random(seed).gauss(0, 0.1)` row-major (E first), `b` zeros; `get_params()`/`set_params()` flat copy with length validation; `logits(context)`; `loss_and_grads(contexts, targets)` analytic flat grads.
6. `Trainer.train_step(contexts, targets, step) -> loss` and `Trainer.train(data, epochs, batch_size=8, seed=0) -> list[float]` — per-epoch shuffle with `Random(seed+epoch)`, one global step counter, example-weighted epoch losses.
7. `save_checkpoint(path, model, optimizer=None, step=0)` / `load_checkpoint(path, model, optimizer=None) -> step` — JSON with params + optimizer state, parent dirs created, size/architecture mismatches raise `ValueError`, missing file propagates `FileNotFoundError`.

Run the tests (gradients are finite-difference checked; the model must overfit a repeating sequence):

```bash
./learn test 09-04
```

---

## 4. Further Reading

- Loshchilov & Hutter, *Decoupled Weight Decay Regularization* (AdamW), ICLR 2019.
- Brown et al., *Language Models are Few-Shot Learners* (GPT-3) — cosine schedule with warmup and AdamW in production-scale training.
- Karpathy, *minGPT* — a compact GPT training loop to compare against your `Trainer`.
- Kingma & Ba, *Adam: A Method for Stochastic Optimization*, ICLR 2015.
