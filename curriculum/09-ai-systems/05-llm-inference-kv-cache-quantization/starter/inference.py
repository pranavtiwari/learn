"""Lesson 09-05: LLM Inference — KV Cache, Sampling & INT8 Quantization (starter)."""

from __future__ import annotations

import math
import random


def softmax(logits: list[float]) -> list[float]:
    """Numerically stable softmax. ValueError on empty or non-finite logits."""
    raise NotImplementedError("TODO: implement softmax")


def sample_token(
    logits: list[float],
    temperature: float = 1.0,
    top_k: int | None = None,
    top_p: float | None = None,
    rng: random.Random | None = None,
) -> int:
    """Sample one token index.

    temperature==0 is greedy argmax (lowest index on ties). Otherwise scale
    logits by 1/temperature, optionally keep only the top_k highest logits
    and/or the smallest nucleus (top_p) of tokens covering top_p probability
    mass, renormalize, and draw with rng (default random.Random(0) if None
    is replaced by a fresh Random(0) for determinism of a single call).
    """
    raise NotImplementedError("TODO: implement sample_token")


def matvec(matrix: list[list[float]], vec: list[float]) -> list[float]:
    """matrix (out x in) times vec (in,). ValueError on shape mismatch."""
    raise NotImplementedError("TODO: implement matvec")


class KVCache:
    """Fixed-capacity single-sequence KV cache with FIFO eviction."""

    def __init__(self, capacity: int, dim: int) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be > 0")
        if dim <= 0:
            raise ValueError("dim must be > 0")
        self._capacity = capacity
        self._dim = dim
        self._keys: list[list[float]] = []
        self._values: list[list[float]] = []

    def __len__(self) -> int:
        raise NotImplementedError("TODO: implement KVCache.__len__")

    def append(self, key: list[float], value: list[float]) -> int:
        """Append one (k, v); evict oldest when full. Returns position."""
        raise NotImplementedError("TODO: implement KVCache.append")

    def keys(self) -> list[list[float]]:
        raise NotImplementedError("TODO: implement KVCache.keys")

    def values(self) -> list[list[float]]:
        raise NotImplementedError("TODO: implement KVCache.values")


def attention_step(
    query: list[float], keys: list[list[float]], values: list[list[float]]
) -> tuple[list[float], list[float]]:
    """Scaled dot-product attention. Returns (output, weights).

    weights = softmax(q . k_i / sqrt(d)); output = sum_i w_i * v_i.
    ValueError on empty inputs, ragged shapes, or NaN/inf.
    """
    raise NotImplementedError("TODO: implement attention_step")


def _check_matrix(matrix: list[list[float]], name: str) -> tuple[int, int]:
    if not matrix:
        raise ValueError(f"{name} must be non-empty")
    width = len(matrix[0])
    if width == 0:
        raise ValueError(f"{name} rows must be non-empty")
    for row in matrix:
        if len(row) != width:
            raise ValueError(f"{name} must be rectangular")
        for x in row:
            if not math.isfinite(x):
                raise ValueError(f"{name} must contain only finite values")
    return len(matrix), width


class CachedDecoder:
    """Single-head causal decoder with a KV cache and tied LM head.

    embed: vocab x d_model token embeddings (also the output head).
    Wq, Wk, Wv, Wo: d_model x d_model projection matrices.
    step(token_id) embeds the token, appends its k/v to the cache, attends
    over the cache, projects with Wo, and returns vocab logits.
    """

    def __init__(
        self,
        embed: list[list[float]],
        Wq: list[list[float]],
        Wk: list[list[float]],
        Wv: list[list[float]],
        Wo: list[list[float]],
        max_len: int = 128,
    ) -> None:
        raise NotImplementedError("TODO: implement CachedDecoder.__init__")

    def reset(self) -> None:
        raise NotImplementedError("TODO: implement CachedDecoder.reset")

    def step(self, token_id: int) -> list[float]:
        raise NotImplementedError("TODO: implement CachedDecoder.step")

    @property
    def cache_len(self) -> int:
        raise NotImplementedError("TODO: implement CachedDecoder.cache_len")


def decode_uncached(
    tokens: list[int],
    embed: list[list[float]],
    Wq: list[list[float]],
    Wk: list[list[float]],
    Wv: list[list[float]],
    Wo: list[list[float]],
) -> list[list[float]]:
    """Reference (no cache): per-position logits recomputed from scratch.

    Position i attends causally to positions 0..i only. This is the naive
    O(T^2)-attention reference CachedDecoder must match exactly.
    """
    raise NotImplementedError("TODO: implement decode_uncached")


def generate_cached(
    embed: list[list[float]],
    Wq: list[list[float]],
    Wk: list[list[float]],
    Wv: list[list[float]],
    Wo: list[list[float]],
    prompt: list[int],
    max_new_tokens: int,
    temperature: float = 1.0,
    top_k: int | None = None,
    top_p: float | None = None,
    seed: int = 0,
) -> list[int]:
    """Greedy/sampled generation with a fresh CachedDecoder.

    Returns prompt + generated tokens. Cache capacity covers the full
    output length so logits match decode_uncached on every prefix.
    """
    raise NotImplementedError("TODO: implement generate_cached")


def quantize_symmetric_int8(
    matrix: list[list[float]],
) -> tuple[list[list[int]], list[float]]:
    """Per-row symmetric INT8 quantization.

    scale_i = max(abs(row_i)) / 127 (1.0 for an all-zero row);
    q = round-half-away-from-zero(x / scale), clamped to [-127, 127].
    Per-element dequantization error is at most scale_i / 2.
    """
    raise NotImplementedError("TODO: implement quantize_symmetric_int8")


def dequantize_int8(
    q: list[list[int]], scales: list[float]
) -> list[list[float]]:
    """Inverse of quantize_symmetric_int8. ValueError on shape/scale issues."""
    raise NotImplementedError("TODO: implement dequantize_int8")


def quantized_matvec(
    q: list[list[int]], scales: list[float], vec: list[float]
) -> list[float]:
    """INT8 matvec via on-the-fly dequantization.

    Error vs matvec(dequantize(q, scales), vec) is zero; vs the original
    float matvec each output is bounded by (scale_i/2) * sum(|vec_j|).
    """
    raise NotImplementedError("TODO: implement quantized_matvec")
