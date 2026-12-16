"""Lesson 09-04: Training Loops, AdamW & Tiny Language Model (starter)."""

from __future__ import annotations

import random
from pathlib import Path


def softmax_cross_entropy(
    logits: list[list[float]], targets: list[int]
) -> tuple[float, list[list[float]]]:
    """Mean cross-entropy loss and gradient w.r.t. logits.

    Numerically stable (subtract per-row max). Raises ValueError on empty
    input, length mismatch, ragged rows, or out-of-range targets.
    """
    raise NotImplementedError("TODO: implement softmax_cross_entropy")


def clip_grad_norm(
    grads: list[float], max_norm: float
) -> tuple[list[float], float]:
    """Return (clipped copy, original global L2 norm). ValueError if max_norm <= 0."""
    raise NotImplementedError("TODO: implement clip_grad_norm")


class CosineSchedule:
    """Linear warmup followed by cosine decay to lr_min."""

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
        """Learning rate at 0-based step; beyond total_steps -> lr_min."""
        raise NotImplementedError("TODO: implement CosineSchedule.lr_at")


class AdamW:
    """Adam with decoupled weight decay applied directly to parameters."""

    def __init__(
        self,
        lr: float = 1e-3,
        betas: tuple[float, float] = (0.9, 0.999),
        eps: float = 1e-8,
        weight_decay: float = 0.01,
    ) -> None:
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
        self.lr = float(lr)
        self.betas: tuple[float, float] = (b1, b2)
        self.eps = float(eps)
        self.weight_decay = float(weight_decay)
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
        """One in-place AdamW update. Lazily inits zero m/v on first call."""
        raise NotImplementedError("TODO: implement AdamW.step")

    def state_dict(self) -> dict:
        """Snapshot optimizer state (copies) for checkpointing."""
        raise NotImplementedError("TODO: implement AdamW.state_dict")

    def load_state_dict(self, state: dict) -> None:
        """Restore optimizer state from state_dict output."""
        raise NotImplementedError("TODO: implement AdamW.load_state_dict")


class TinyLM:
    """Mean-pooled embedding LM: logits = W @ mean(E[token]) + b.

    Flat layout: E row-major (V*d), then W row-major (V*d), then b (V).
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
        self.E: list[list[float]] = [
            [rng.gauss(0.0, 0.1) for _ in range(self.d_model)]
            for _ in range(self.vocab_size)
        ]
        self.W: list[list[float]] = [
            [rng.gauss(0.0, 0.1) for _ in range(self.d_model)]
            for _ in range(self.vocab_size)
        ]
        self.b: list[float] = [0.0] * self.vocab_size

    def num_params(self) -> int:
        return 2 * self.vocab_size * self.d_model + self.vocab_size

    def get_params(self) -> list[float]:
        """Flat copy: E row-major, then W row-major, then b."""
        raise NotImplementedError("TODO: implement TinyLM.get_params")

    def set_params(self, flat: list[float]) -> None:
        """Load a flat parameter vector; ValueError on wrong length."""
        raise NotImplementedError("TODO: implement TinyLM.set_params")

    def logits(self, context: list[int]) -> list[float]:
        """Logits for one context of exactly context_len valid token ids."""
        raise NotImplementedError("TODO: implement TinyLM.logits")

    def loss_and_grads(
        self, contexts: list[list[int]], targets: list[int]
    ) -> tuple[float, list[float]]:
        """Mean CE loss plus analytic flat gradients (same layout as get_params)."""
        raise NotImplementedError("TODO: implement TinyLM.loss_and_grads")


class Trainer:
    """Minibatch loop: loss -> clip -> AdamW step with scheduled lr."""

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
        """One optimization step on a batch; returns pre-update mean loss."""
        raise NotImplementedError("TODO: implement Trainer.train_step")

    def train(
        self,
        data: list[tuple[list[int], int]],
        epochs: int,
        batch_size: int = 8,
        seed: int = 0,
    ) -> list[float]:
        """Train for epochs passes; return per-epoch (example-weighted) losses."""
        raise NotImplementedError("TODO: implement Trainer.train")


def save_checkpoint(
    path: str | Path,
    model: TinyLM,
    optimizer: AdamW | None = None,
    step: int = 0,
) -> None:
    """Write a JSON checkpoint, creating parent directories as needed."""
    raise NotImplementedError("TODO: implement save_checkpoint")


def load_checkpoint(
    path: str | Path,
    model: TinyLM,
    optimizer: AdamW | None = None,
) -> int:
    """Restore model/optimizer from a checkpoint; return stored step."""
    raise NotImplementedError("TODO: implement load_checkpoint")
