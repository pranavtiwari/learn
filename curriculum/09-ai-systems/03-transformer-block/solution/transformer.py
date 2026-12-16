"""Lesson 09-03: Multi-Head Causal Self-Attention & Pre-LN Transformer Block."""

from __future__ import annotations

import math
import random

Vector = list[float]
Matrix = list[list[float]]


def _init_matrix(rows: int, cols: int, std: float, rng: random.Random) -> Matrix:
    return [[rng.gauss(0.0, std) for _ in range(cols)] for _ in range(rows)]


def _add_matrices(a: Matrix, b: Matrix) -> Matrix:
    if len(a) != len(b) or (a and len(a[0]) != len(b[0])):
        raise ValueError("matrix shapes do not match for elementwise addition")
    return [[x + y for x, y in zip(ra, rb)] for ra, rb in zip(a, b)]


def matmul(a: Matrix, b: Matrix) -> Matrix:
    """Multiply two 2D matrices A [M, K] and B [K, N] -> [M, N]."""
    if not a or not b or not a[0] or not b[0]:
        raise ValueError("matmul requires non-empty matrices")
    k_a = len(a[0])
    if any(len(row) != k_a for row in a):
        raise ValueError("ragged matrix A")
    k_b = len(b)
    n_cols = len(b[0])
    if any(len(row) != n_cols for row in b):
        raise ValueError("ragged matrix B")
    if k_a != k_b:
        raise ValueError(f"incompatible shapes for matmul: ({len(a)}, {k_a}) @ ({k_b}, {n_cols})")

    b_t = transpose(b)
    return [
        [math.fsum(x * y for x, y in zip(row_a, col_b)) for col_b in b_t]
        for row_a in a
    ]


def transpose(a: Matrix) -> Matrix:
    """Transpose a 2D matrix [M, N] -> [N, M]."""
    if not a or not a[0]:
        raise ValueError("transpose requires a non-empty matrix")
    cols = len(a[0])
    if any(len(row) != cols for row in a):
        raise ValueError("ragged matrix in transpose")
    return [[a[r][c] for r in range(len(a))] for c in range(cols)]


def softmax_rows(x: Matrix) -> Matrix:
    """Apply numerically stable softmax independently to each row of x (supports -inf)."""
    out: Matrix = []
    for row in x:
        if not row:
            raise ValueError("softmax_rows encountered an empty row")
        m = max(row)
        if m == -math.inf:
            out.append([0.0] * len(row))
            continue
        exps = [0.0 if v == -math.inf else math.exp(v - m) for v in row]
        denom = math.fsum(exps)
        out.append([e / denom for e in exps])
    return out


def layer_norm(x: Matrix, gamma: Vector, beta: Vector, eps: float = 1e-5) -> Matrix:
    """Apply per-token Layer Normalization with affine scale gamma and shift beta."""
    if not x or not x[0]:
        raise ValueError("layer_norm requires non-empty input")
    if eps < 0.0:
        raise ValueError("eps must be >= 0")
    d = len(x[0])
    if len(gamma) != d or len(beta) != d:
        raise ValueError("gamma/beta length must match feature dimension")

    out: Matrix = []
    for row in x:
        if len(row) != d:
            raise ValueError("ragged matrix in layer_norm")
        mean = math.fsum(row) / d
        var = math.fsum((v - mean) ** 2 for v in row) / d
        denom_sq = var + eps
        if denom_sq <= 0.0:
            raise ValueError("layer_norm encountered zero variance with eps == 0")
        inv_std = 1.0 / math.sqrt(denom_sq)
        out.append([gamma[j] * (row[j] - mean) * inv_std + beta[j] for j in range(d)])
    return out


def gelu(x: float) -> float:
    """Exact Gaussian Error Linear Unit: 0.5 * x * (1 + erf(x / sqrt(2)))."""
    return 0.5 * x * (1.0 + math.erf(x / math.sqrt(2.0)))


def sinusoidal_positional_encoding(seq_len: int, d_model: int) -> Matrix:
    """Compute Vaswani et al. (2017) sinusoidal positional encodings [seq_len, d_model]."""
    if seq_len < 0 or d_model <= 0:
        raise ValueError("seq_len must be >= 0 and d_model > 0")
    pe: Matrix = []
    for pos in range(seq_len):
        row: Vector = []
        for i in range(d_model):
            angle = pos / (10000.0 ** ((2 * (i // 2)) / d_model))
            row.append(math.sin(angle) if i % 2 == 0 else math.cos(angle))
        pe.append(row)
    return pe


def scaled_dot_product_attention(
    q: Matrix,
    k: Matrix,
    v: Matrix,
    causal: bool = True,
) -> tuple[Matrix, Matrix]:
    """Compute Attention(Q, K, V) = softmax((Q K^T) / sqrt(d_k) + M) V."""
    if not q or not k or not v or not q[0] or not k[0] or not v[0]:
        raise ValueError("q, k, v must be non-empty with positive feature dimension")
    t_q = len(q)
    t_k = len(k)
    d_k = len(q[0])
    if d_k <= 0 or len(k[0]) != d_k or len(v) != t_k:
        raise ValueError("incompatible Q, K, V dimensions")
    d_v = len(v[0])
    if any(len(row) != d_k for row in q) or any(len(row) != d_k for row in k) or any(len(row) != d_v for row in v):
        raise ValueError("ragged Q, K, or V matrix")

    scale = 1.0 / math.sqrt(d_k)
    raw_scores = matmul(q, transpose(k))
    scores: Matrix = []
    for i in range(t_q):
        row: Vector = []
        for j in range(t_k):
            if causal and j > i:
                row.append(-math.inf)
            else:
                row.append(raw_scores[i][j] * scale)
        scores.append(row)

    weights = softmax_rows(scores)
    output = matmul(weights, v)
    return output, weights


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
        q = matmul(x, self.w_q)
        k = matmul(x, self.w_k)
        v = matmul(x, self.w_v)

        t_len = len(x)
        head_outputs: list[Matrix] = []
        head_weights: list[Matrix] = []
        for h in range(self.n_heads):
            lo = h * self.d_head
            hi = lo + self.d_head
            q_h = [row[lo:hi] for row in q]
            k_h = [row[lo:hi] for row in k]
            v_h = [row[lo:hi] for row in v]
            out_h, w_h = scaled_dot_product_attention(q_h, k_h, v_h, causal=causal)
            head_outputs.append(out_h)
            head_weights.append(w_h)

        concat: Matrix = []
        for t in range(t_len):
            row: Vector = []
            for h in range(self.n_heads):
                row.extend(head_outputs[h][t])
            concat.append(row)

        output = matmul(concat, self.w_o)
        return output, head_weights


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
        hidden = matmul(x, self.w1)
        activated: Matrix = [
            [gelu(val + self.b1[j]) for j, val in enumerate(row)]
            for row in hidden
        ]
        projected = matmul(activated, self.w2)
        return [
            [val + self.b2[j] for j, val in enumerate(row)]
            for row in projected
        ]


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
        attn_out, _ = self.attn.forward(layer_norm(x, self.gamma1, self.beta1), causal=causal)
        h = _add_matrices(x, attn_out)
        ffn_out = self.ffn.forward(layer_norm(h, self.gamma2, self.beta2))
        return _add_matrices(h, ffn_out)
