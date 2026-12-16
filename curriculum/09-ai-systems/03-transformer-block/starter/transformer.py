"""Lesson 09-03: Multi-Head Causal Self-Attention & Pre-LN Transformer Block."""

from __future__ import annotations

import math
import random

Vector = list[float]
Matrix = list[list[float]]


def _init_matrix(rows: int, cols: int, std: float, rng: random.Random) -> Matrix:
    return [[rng.gauss(0.0, std) for _ in range(cols)] for _ in range(rows)]


def matmul(a: Matrix, b: Matrix) -> Matrix:
    """Multiply two 2D matrices A [M, K] and B [K, N] -> [M, N]."""
    raise NotImplementedError("TODO: implement matmul")


def transpose(a: Matrix) -> Matrix:
    """Transpose a 2D matrix [M, N] -> [N, M]."""
    raise NotImplementedError("TODO: implement transpose")


def softmax_rows(x: Matrix) -> Matrix:
    """Apply numerically stable softmax independently to each row of x (supports -inf)."""
    raise NotImplementedError("TODO: implement softmax_rows")


def layer_norm(x: Matrix, gamma: Vector, beta: Vector, eps: float = 1e-5) -> Matrix:
    """Apply per-token Layer Normalization with affine scale gamma and shift beta."""
    raise NotImplementedError("TODO: implement layer_norm")


def gelu(x: float) -> float:
    """Exact Gaussian Error Linear Unit: 0.5 * x * (1 + erf(x / sqrt(2)))."""
    raise NotImplementedError("TODO: implement gelu")


def sinusoidal_positional_encoding(seq_len: int, d_model: int) -> Matrix:
    """Compute Vaswani et al. (2017) sinusoidal positional encodings [seq_len, d_model]."""
    raise NotImplementedError("TODO: implement sinusoidal_positional_encoding")


def scaled_dot_product_attention(
    q: Matrix,
    k: Matrix,
    v: Matrix,
    causal: bool = True,
) -> tuple[Matrix, Matrix]:
    """Compute Attention(Q, K, V) = softmax((Q K^T) / sqrt(d_k) + M) V.

    Returns (output, attention_weights).
    """
    raise NotImplementedError("TODO: implement scaled_dot_product_attention")


class MultiHeadAttention:
    """Multi-head self-attention with seeded linear projections W_q, W_k, W_v, W_o."""

    def __init__(self, d_model: int, n_heads: int, seed: int = 0) -> None:
        if d_model <= 0 or n_heads <= 0 or d_model % n_heads != 0:
            raise ValueError(f"d_model ({d_model}) must be positively divisible by n_heads ({n_heads})")
        self.d_model = d_model
        self.n_heads = n_heads
        self.d_head = d_model // n_heads

        rng = random.Random(seed)
        std = 1.0 / math.sqrt(d_model)
        self.w_q: Matrix = _init_matrix(d_model, d_model, std, rng)
        self.w_k: Matrix = _init_matrix(d_model, d_model, std, rng)
        self.w_v: Matrix = _init_matrix(d_model, d_model, std, rng)
        self.w_o: Matrix = _init_matrix(d_model, d_model, std, rng)

    def forward(self, x: Matrix, causal: bool = True) -> tuple[Matrix, list[Matrix]]:
        """Run multi-head attention on x [T, d_model], returning (output, head_weights)."""
        raise NotImplementedError("TODO: implement MultiHeadAttention.forward")


class FeedForward:
    """Position-wise 2-layer MLP with GELU activation: GELU(x W1 + b1) W2 + b2."""

    def __init__(self, d_model: int, d_ff: int | None = None, seed: int = 0) -> None:
        resolved_d_ff = 4 * d_model if d_ff is None else d_ff
        if d_model <= 0 or resolved_d_ff <= 0:
            raise ValueError(f"d_model ({d_model}) and d_ff ({resolved_d_ff}) must be positive")
        self.d_model = d_model
        self.d_ff = resolved_d_ff

        rng = random.Random(seed)
        self.w1: Matrix = _init_matrix(d_model, self.d_ff, 1.0 / math.sqrt(d_model), rng)
        self.b1: Vector = [0.0] * self.d_ff
        self.w2: Matrix = _init_matrix(self.d_ff, d_model, 1.0 / math.sqrt(self.d_ff), rng)
        self.b2: Vector = [0.0] * d_model

    def forward(self, x: Matrix) -> Matrix:
        """Apply position-wise feed-forward network to x [T, d_model]."""
        raise NotImplementedError("TODO: implement FeedForward.forward")


class TransformerBlock:
    """Pre-LN GPT-style Transformer block."""

    def __init__(
        self,
        d_model: int,
        n_heads: int,
        d_ff: int | None = None,
        seed: int = 0,
    ) -> None:
        if d_model <= 0:
            raise ValueError(f"d_model ({d_model}) must be positive")
        self.gamma1: Vector = [1.0] * d_model
        self.beta1: Vector = [0.0] * d_model
        self.attn = MultiHeadAttention(d_model, n_heads, seed=seed)
        self.gamma2: Vector = [1.0] * d_model
        self.beta2: Vector = [0.0] * d_model
        self.ffn = FeedForward(d_model, d_ff=d_ff, seed=seed + 1)

    def forward(self, x: Matrix, causal: bool = True) -> Matrix:
        """Apply Pre-LN Attention + residual, then Pre-LN FFN + residual."""
        raise NotImplementedError("TODO: implement TransformerBlock.forward")
