# Hints for 09-04: Training Loops, AdamW & Tiny Language Model

## Level 1 — See the Whole Loop Before the Pieces

The loop is always the same five beats: forward (logits) -> loss -> backward (flat grads) -> clip -> optimizer step at the scheduled learning rate. `Trainer.train_step` is just those beats wired together, so get each pure function right in isolation first (CE, clip, schedule, AdamW) and only then hand-derive the TinyLM gradients. Remember AdamW's one structural twist: weight decay acts on the parameter *directly*, separately from the gradient — it is not L2 added into `g`.

## Level 2 — Stable CE, Clipping, Schedule, and AdamW Invariants

- **Stable softmax CE:** subtract the row max `m` before `exp`. Loss per row is `-(logit[target]-m) + log(sum(exp(x-m)))`; never exponentiate raw logits like `1000.0`.
- **Gradient:** `(softmax - onehot) / N` where `N` is the number of rows (mean loss), not the vocab size.
- **Clipping:** norm is global over the whole flat list, `sqrt(sum(g^2))`; scale *all* entries by `max_norm/norm` only when the norm exceeds the cap, and return the *original* norm.
- **Schedule:** warmup is linear in `step+1`; after warmup, progress `(step-warmup)/(total-warmup)` clamped to `[0,1]` feeds `lr_min + 0.5*(lr_max-lr_min)*(1+cos(pi*progress))`; past `total` stays at `lr_min`.
- **AdamW:** decay first (`p -= lr*wd*p`), then moments, then bias correction `mhat = m/(1-b1^t)`, `vhat = v/(1-b2^t)`. With constant gradient `g`, every corrected step moves `p` by almost exactly `lr * sign(g)` — a great sanity check (the hand-check: `p=1, g=0.1, lr=0.1, wd=0.01` gives `0.999 - 0.1*0.1/(0.1+eps) ≈ 0.899`).

## Level 3 — Manual Backprop Through Mean-Pool + Head, and Pitfalls

### Derivation (per example, `dlogits = (softmax-onehot)/N`)

```text
h        = mean of E[token] over the context
dh[j]    = sum_v W[v][j] * dlogits[v]          # W^T dlogits
dW[v][j] += dlogits[v] * h[j]                  # outer product, accumulated
db[v]    += dlogits[v]
dE[tok]  += dh / context_len   for EACH occurrence of tok (scatter-add)
```

### Pitfalls

- **Repeated tokens accumulate.** If `3` appears twice, its embedding gradient gets `dh/len` twice — use `+=`, never `=`.
- **Don't double-divide by N.** `dlogits` already carries the `/N`; `dW`, `db`, `dh` inherit it. Dividing again shrinks gradients silently (finite differences will catch this — that is the point of the grad-check test).
- **Flat layout is a contract:** `E` row-major, then `W` row-major, then `b`. Checkpointing and the optimizer both speak flat lists; `get_params`/`set_params` are the only translators.
- **AdamW state lazily sizes itself** on the first `step`; a later different-sized vector must raise `ValueError`, not silently truncate.
- **Epoch loss is example-weighted:** a short final batch counts proportionally less. Shuffle a *copy* per epoch with `Random(seed+epoch)`; keep one global step counter across epochs so the schedule doesn't restart.
