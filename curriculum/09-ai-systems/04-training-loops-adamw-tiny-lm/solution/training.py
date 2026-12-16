"""Lesson 09-04: Training Loops, AdamW & Tiny Language Model.

Pure-Python (stdlib only) training machinery: numerically stable softmax
cross-entropy, global-norm gradient clipping, a warmup+cosine learning-rate
schedule, decoupled AdamW, a tiny mean-pooled embedding language model with
hand-derived analytic gradients, a minibatch trainer, and JSON checkpoints.
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path


# ---------------------------------------------------------------------------
# Loss
# ---------------------------------------------------------------------------

def softmax_cross_entropy(
    logits: list[list[float]], targets: list[int]
) -> tuple[float, list[list[float]]]:
    """Mean cross-entropy loss and its gradient w.r.t. ``logits``.

    Numerically stable: each row's max is subtracted before exponentiating.
    ``grad[i][v] = (softmax(logits[i])[v] - onehot(targets[i])[v]) / N``.

    Raises:
        ValueError: if ``logits`` is empty, lengths mismatch, a row is
            empty/ragged, or a target is out of range.
    """
    if not logits:
        raise ValueError("logits must be non-empty")
    if len(targets) != len(logits):
        raise ValueError("targets length must match logits length")
    n = len(logits)
    vocab = len(logits[0])
    if vocab == 0:
        raise ValueError("logit rows must be non-empty")
    for row in logits:
        if len(row) != vocab:
            raise ValueError("logit rows must all have the same length")
    for t in targets:
        if isinstance(t, bool) or not isinstance(t, int) or t < 0 or t >= vocab:
            raise ValueError(f"target {t!r} out of range [0, {vocab})")

    total_loss = 0.0
    grads: list[list[float]] = []
    for row, target in zip(logits, targets):
        m = max(row)
        exps = [math.exp(x - m) for x in row]
        s = sum(exps)
        # -log softmax(target) = -(target - m) + log(sum(exp(x - m)))
        total_loss += -(row[target] - m) + math.log(s)
        probs = [e / s for e in exps]
        probs[target] -= 1.0
        grads.append([p / n for p in probs])
    return total_loss / n, grads


# ---------------------------------------------------------------------------
# Gradient clipping
# ---------------------------------------------------------------------------

def clip_grad_norm(
    grads: list[float], max_norm: float
) -> tuple[list[float], float]:
    """Clip ``grads`` by global L2 norm.

    Returns ``(clipped_copy, original_norm)``. If the norm exceeds
    ``max_norm`` every entry is scaled by ``max_norm / norm``; otherwise an
    unscaled copy is returned. Raises ``ValueError`` if ``max_norm <= 0``.
    """
    if max_norm <= 0:
        raise ValueError("max_norm must be positive")
    norm = math.hypot(*grads)
    if norm > max_norm:
        scale = max_norm / norm
        return [g * scale for g in grads], norm
    return list(grads), norm


# ---------------------------------------------------------------------------
# Learning-rate schedule
# ---------------------------------------------------------------------------

class CosineSchedule:
    """Linear warmup followed by cosine decay to ``lr_min``."""

    def __init__(
        self,
        lr_max: float,
        lr_min: float,
        warmup_steps: int,
        total_steps: int,
    ) -> None:
        if warmup_steps < 0:
            raise ValueError("warmup_steps must be >= 0")
        if total_steps <= warmup_steps:
            raise ValueError("total_steps must be greater than warmup_steps")
        if lr_min < 0:
            raise ValueError("lr_min must be >= 0")
        if lr_max < lr_min:
            raise ValueError("lr_max must be >= lr_min")
        self.lr_max = float(lr_max)
        self.lr_min = float(lr_min)
        self.warmup_steps = int(warmup_steps)
        self.total_steps = int(total_steps)

    def lr_at(self, step: int) -> float:
        """Learning rate at ``step`` (0-based). Beyond total -> ``lr_min``."""
        if step < 0:
            raise ValueError("step must be >= 0")
        if self.warmup_steps > 0 and step < self.warmup_steps:
            return self.lr_max * (step + 1) / self.warmup_steps
        if step >= self.total_steps:
            return self.lr_min
        progress = (step - self.warmup_steps) / (self.total_steps - self.warmup_steps)
        progress = min(1.0, max(0.0, progress))
        return self.lr_min + 0.5 * (self.lr_max - self.lr_min) * (
            1.0 + math.cos(math.pi * progress)
        )


# ---------------------------------------------------------------------------
# AdamW
# ---------------------------------------------------------------------------

class AdamW:
    """Adam with decoupled weight decay (Loshchilov & Hutter, 2017).

    Weight decay is applied directly to the parameters
    (``p -= lr * wd * p``) *before* the moment update and is never mixed into
    the gradient, unlike L2 regularization inside Adam.
    """

    @staticmethod
    def _validate_hyperparams(
        lr: float,
        betas: tuple[float, float] | list[float],
        eps: float,
        weight_decay: float,
    ) -> tuple[float, tuple[float, float], float, float]:
        if lr < 0:
            raise ValueError("lr must be >= 0")
        if len(betas) != 2:
            raise ValueError("betas must be a (beta1, beta2) pair")
        b1, b2 = float(betas[0]), float(betas[1])
        if not (0.0 <= b1 < 1.0) or not (0.0 <= b2 < 1.0):
            raise ValueError("betas must lie in [0, 1)")
        if eps <= 0:
            raise ValueError("eps must be > 0")
        if weight_decay < 0:
            raise ValueError("weight_decay must be >= 0")
        return float(lr), (b1, b2), float(eps), float(weight_decay)

    def __init__(
        self,
        lr: float = 1e-3,
        betas: tuple[float, float] = (0.9, 0.999),
        eps: float = 1e-8,
        weight_decay: float = 0.01,
    ) -> None:
        self.lr, self.betas, self.eps, self.weight_decay = self._validate_hyperparams(
            lr, betas, eps, weight_decay
        )
        self.m: list[float] = []
        self.v: list[float] = []
        self.t: int = 0
        self._initialized: bool = False

    def step(
        self,
        params: list[float],
        grads: list[float],
        lr: float | None = None,
    ) -> None:
        """One in-place AdamW update of the flat ``params`` list."""
        if len(params) != len(grads):
            raise ValueError("params and grads must have the same length")
        eff_lr = self.lr if lr is None else float(lr)
        if eff_lr < 0:
            raise ValueError("lr must be >= 0")
        if not self._initialized:
            if self.t != 0:
                raise ValueError("optimizer state size mismatch")
            self.m = [0.0] * len(params)
            self.v = [0.0] * len(params)
            self._initialized = True
        if len(self.m) != len(params) or len(self.v) != len(params):
            raise ValueError("params size does not match optimizer state")

        b1, b2 = self.betas
        self.t += 1
        bc1 = 1.0 - b1 ** self.t
        bc2 = 1.0 - b2 ** self.t
        for i in range(len(params)):
            # 1) Decoupled decay FIRST, not folded into the gradient.
            if self.weight_decay:
                params[i] -= eff_lr * self.weight_decay * params[i]
            # 2) Biased moment estimates.
            g = grads[i]
            self.m[i] = b1 * self.m[i] + (1.0 - b1) * g
            self.v[i] = b2 * self.v[i] + (1.0 - b2) * g * g
            # 3) Bias correction.
            mhat = self.m[i] / bc1
            vhat = self.v[i] / bc2
            # 4) Adam step.
            params[i] -= eff_lr * mhat / (math.sqrt(vhat) + self.eps)

    def state_dict(self) -> dict:
        """Snapshot optimizer state (copies) for checkpointing."""
        return {
            "m": list(self.m),
            "v": list(self.v),
            "t": self.t,
            "lr": self.lr,
            "betas": [self.betas[0], self.betas[1]],
            "eps": self.eps,
            "weight_decay": self.weight_decay,
        }

    def load_state_dict(self, state: dict) -> None:
        """Restore optimizer state from :meth:`state_dict` output."""
        m = list(state.get("m", []))
        v = list(state.get("v", []))
        if len(m) != len(v):
            raise ValueError("state m and v must have the same length")
        t_raw = state.get("t", 0)
        if isinstance(t_raw, bool) or not isinstance(t_raw, int) or t_raw < 0:
            raise ValueError("state t must be a non-negative integer")
        lr = state.get("lr", self.lr)
        betas = state.get("betas", self.betas)
        eps = state.get("eps", self.eps)
        weight_decay = state.get("weight_decay", self.weight_decay)
        lr_val, betas_val, eps_val, wd_val = self._validate_hyperparams(
            lr, betas, eps, weight_decay
        )
        self.m = [float(x) for x in m]
        self.v = [float(x) for x in v]
        self.t = t_raw
        self.lr = lr_val
        self.betas = betas_val
        self.eps = eps_val
        self.weight_decay = wd_val
        self._initialized = bool(self.m) or self.t > 0


# ---------------------------------------------------------------------------
# Tiny language model: mean-pooled embeddings + linear head
# ---------------------------------------------------------------------------

class TinyLM:
    """Bag-of-embeddings LM: ``logits = W @ mean(E[token]) + b``.

    Flat parameter layout (the checkpoint / gradient contract)::

        params = E row-major (vocab*d_model) ++ W row-major (vocab*d_model) ++ b (vocab)
    """

    def __init__(
        self,
        vocab_size: int,
        d_model: int = 16,
        context_len: int = 4,
        seed: int = 0,
    ) -> None:
        if vocab_size <= 0 or d_model <= 0 or context_len <= 0:
            raise ValueError("vocab_size, d_model and context_len must be > 0")
        self.vocab_size = int(vocab_size)
        self.d_model = int(d_model)
        self.context_len = int(context_len)
        rng = random.Random(seed)
        # Row-major draws: E first, then W, from a single seeded stream.
        self.E: list[list[float]] = [
            [rng.gauss(0.0, 0.1) for _ in range(self.d_model)]
            for _ in range(self.vocab_size)
        ]
        self.W: list[list[float]] = [
            [rng.gauss(0.0, 0.1) for _ in range(self.d_model)]
            for _ in range(self.vocab_size)
        ]
        self.b: list[float] = [0.0] * self.vocab_size

    # -- flat <-> structured -------------------------------------------

    def num_params(self) -> int:
        return 2 * self.vocab_size * self.d_model + self.vocab_size

    def get_params(self) -> list[float]:
        flat: list[float] = []
        for row in self.E:
            flat.extend(row)
        for row in self.W:
            flat.extend(row)
        flat.extend(self.b)
        return flat

    def set_params(self, flat: list[float]) -> None:
        if len(flat) != self.num_params():
            raise ValueError(
                f"expected {self.num_params()} params, got {len(flat)}"
            )
        d, v = self.d_model, self.vocab_size
        idx = 0
        # fill in place row by row
        for i in range(v):
            for j in range(d):
                self.E[i][j] = float(flat[idx]); idx += 1
        for i in range(v):
            for j in range(d):
                self.W[i][j] = float(flat[idx]); idx += 1
        for i in range(v):
            self.b[i] = float(flat[idx]); idx += 1

    # -- forward --------------------------------------------------------

    def _validate_context(self, context: list[int]) -> None:
        if len(context) != self.context_len:
            raise ValueError(
                f"context length {len(context)} != {self.context_len}"
            )
        for tok in context:
            if isinstance(tok, bool) or not isinstance(tok, int) or tok < 0 or tok >= self.vocab_size:
                raise ValueError(f"token {tok!r} out of range [0, {self.vocab_size})")

    def _hidden(self, context: list[int]) -> list[float]:
        d = self.d_model
        h = [0.0] * d
        for tok in context:
            row = self.E[tok]
            for j in range(d):
                h[j] += row[j]
        return [x / len(context) for x in h]

    def logits(self, context: list[int]) -> list[float]:
        self._validate_context(context)
        h = self._hidden(context)
        out: list[float] = []
        for v in range(self.vocab_size):
            s = self.b[v]
            wrow = self.W[v]
            for j in range(self.d_model):
                s += wrow[j] * h[j]
            out.append(s)
        return out

    # -- loss + analytic gradients --------------------------------------

    def loss_and_grads(
        self, contexts: list[list[int]], targets: list[int]
    ) -> tuple[float, list[float]]:
        """Mean CE loss and flat gradient (same layout as ``get_params``).

        Per example, with ``dlogits = (softmax - onehot) / N``:
        ``dW[v] += dlogits[v] * h``, ``db[v] += dlogits[v]``,
        ``dh = W^T dlogits``, and ``dE[token] += dh / context_len`` for
        every occurrence of ``token`` in the context.
        """
        if not contexts:
            raise ValueError("contexts must be non-empty")
        if len(contexts) != len(targets):
            raise ValueError("contexts and targets must have the same length")
        for ctx in contexts:
            self._validate_context(ctx)
        for t in targets:
            if isinstance(t, bool) or not isinstance(t, int) or t < 0 or t >= self.vocab_size:
                raise ValueError(f"target {t!r} out of range [0, {self.vocab_size})")

        v_size, d = self.vocab_size, self.d_model
        all_logits = [self.logits(ctx) for ctx in contexts]
        loss, dlogits_all = softmax_cross_entropy(all_logits, list(targets))

        gE = [[0.0] * d for _ in range(v_size)]
        gW = [[0.0] * d for _ in range(v_size)]
        gb = [0.0] * v_size
        for ctx, dlogits in zip(contexts, dlogits_all):
            h = self._hidden(ctx)
            for v in range(v_size):
                dl = dlogits[v]
                gb[v] += dl
                grow = gW[v]
                for j in range(d):
                    grow[j] += dl * h[j]
            dh = [0.0] * d
            for v in range(v_size):
                dl = dlogits[v]
                wrow = self.W[v]
                for j in range(d):
                    dh[j] += wrow[j] * dl
            for tok in ctx:
                erow = gE[tok]
                for j in range(d):
                    erow[j] += dh[j] / len(ctx)

        flat: list[float] = []
        for row in gE:
            flat.extend(row)
        for row in gW:
            flat.extend(row)
        flat.extend(gb)
        return loss, flat


# ---------------------------------------------------------------------------
# Trainer
# ---------------------------------------------------------------------------

class Trainer:
    """Minibatch loop: loss -> clip -> AdamW(step) with the LR schedule."""

    def __init__(
        self,
        model: TinyLM,
        optimizer: AdamW,
        schedule: CosineSchedule,
        max_grad_norm: float = 1.0,
    ) -> None:
        if max_grad_norm <= 0:
            raise ValueError("max_grad_norm must be positive")
        self.model = model
        self.optimizer = optimizer
        self.schedule = schedule
        self.max_grad_norm = float(max_grad_norm)
        self.step_count: int = 0

    def train_step(
        self,
        contexts: list[list[int]],
        targets: list[int],
        step: int,
    ) -> float:
        """One optimization step on a batch; returns the (pre-update) loss."""
        loss, grads = self.model.loss_and_grads(contexts, targets)
        clipped, _ = clip_grad_norm(grads, self.max_grad_norm)
        params = self.model.get_params()
        self.optimizer.step(params, clipped, lr=self.schedule.lr_at(step))
        self.model.set_params(params)
        return loss

    def train(
        self,
        data: list[tuple[list[int], int]],
        epochs: int,
        batch_size: int = 8,
        seed: int = 0,
    ) -> list[float]:
        """Train for ``epochs`` passes; returns per-epoch mean losses.

        Each epoch shuffles a copy of ``data`` with ``Random(seed + epoch)``
        and walks it in sequential batches. A single global step counter
        (starting at 0, continuing across calls) drives the schedule.
        Epoch loss is weighted by the number of examples per batch.
        """
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")
        if epochs < 0:
            raise ValueError("epochs must be >= 0")
        if epochs > 0 and not data:
            raise ValueError("data must be non-empty")
        history: list[float] = []
        for epoch in range(epochs):
            shuffled = list(data)
            random.Random(seed + epoch).shuffle(shuffled)
            weighted = 0.0
            for start in range(0, len(shuffled), batch_size):
                batch = shuffled[start:start + batch_size]
                contexts = [ctx for ctx, _ in batch]
                targets = [t for _, t in batch]
                loss = self.train_step(contexts, targets, self.step_count)
                self.step_count += 1
                weighted += loss * len(batch)
            history.append(weighted / len(shuffled))
        return history


# ---------------------------------------------------------------------------
# Checkpointing
# ---------------------------------------------------------------------------

def save_checkpoint(
    path: str | Path,
    model: TinyLM,
    optimizer: AdamW | None = None,
    step: int = 0,
) -> None:
    """Write a JSON checkpoint, creating parent directories as needed."""
    payload = {
        "vocab_size": model.vocab_size,
        "d_model": model.d_model,
        "context_len": model.context_len,
        "params": model.get_params(),
        "step": int(step),
        "optimizer": optimizer.state_dict() if optimizer is not None else None,
    }
    p = Path(path)
    if p.parent and str(p.parent) not in ("", "."):
        p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload))


def load_checkpoint(
    path: str | Path,
    model: TinyLM,
    optimizer: AdamW | None = None,
) -> int:
    """Restore model (and optimizer, if given and present); return step.

    Raises ``FileNotFoundError`` if ``path`` does not exist and
    ``ValueError`` if the stored architecture/params do not match ``model``.
    """
    p = Path(path)
    data = json.loads(p.read_text())  # FileNotFoundError propagates
    if (
        data.get("vocab_size") != model.vocab_size
        or data.get("d_model") != model.d_model
        or data.get("context_len") != model.context_len
    ):
        raise ValueError("checkpoint architecture does not match model")
    params = data.get("params")
    if params is None or len(params) != model.num_params():
        raise ValueError("checkpoint params do not match model size")
    model.set_params([float(x) for x in params])
    if optimizer is not None and data.get("optimizer") is not None:
        optimizer.load_state_dict(data["optimizer"])
    return int(data.get("step", 0))
