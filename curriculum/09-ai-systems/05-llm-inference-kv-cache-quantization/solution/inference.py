"""Lesson 09-05: LLM Inference — KV Cache, Sampling & INT8 Quantization (solution)."""

from __future__ import annotations

import math
import random


def softmax(logits: list[float]) -> list[float]:
    """Numerically stable softmax. ValueError on empty or non-finite logits."""
    if not logits:
        raise ValueError("logits must be non-empty")
    for x in logits:
        if not math.isfinite(x):
            raise ValueError("logits must be finite")
    m = max(logits)
    exps = [math.exp(x - m) for x in logits]
    total = sum(exps)
    return [e / total for e in exps]


def sample_token(
    logits: list[float],
    temperature: float = 1.0,
    top_k: int | None = None,
    top_p: float | None = None,
    rng: random.Random | None = None,
) -> int:
    """Sample one token index (see starter docstring for the contract)."""
    if not logits:
        raise ValueError("logits must be non-empty")
    for x in logits:
        if not math.isfinite(x):
            raise ValueError("logits must be finite")
    if math.isnan(temperature) or temperature < 0:
        raise ValueError("temperature must be >= 0")
    if top_k is not None and top_k <= 0:
        raise ValueError("top_k must be > 0")
    if top_p is not None and not (0 < top_p <= 1):
        raise ValueError("top_p must be in (0,1]")
    # Greedy: argmax, lowest index on ties.
    if temperature == 0:
        best = 0
        for i in range(1, len(logits)):
            if logits[i] > logits[best]:
                best = i
        return best
    scaled = [x / temperature for x in logits]
    keep = set(range(len(logits)))
    if top_k is not None and top_k < len(logits):
        order = sorted(range(len(logits)), key=lambda i: (-scaled[i], i))
        keep = set(order[:top_k])
    probs_all = softmax(scaled)
    if top_p is not None and top_p < 1:
        order = sorted(keep, key=lambda i: (-probs_all[i], i))
        nucleus: set[int] = set()
        cum = 0.0
        for i in order:
            nucleus.add(i)
            cum += probs_all[i]
            if cum >= top_p:
                break
        keep = nucleus
    idxs = sorted(keep)
    sub = [scaled[i] for i in idxs]
    probs = softmax(sub)
    r = rng.random() if rng is not None else random.Random(0).random()
    cum = 0.0
    for idx, p in zip(idxs, probs):
        cum += p
        if r < cum:
            return idx
    return idxs[-1]


def matvec(matrix: list[list[float]], vec: list[float]) -> list[float]:
    """matrix (out x in) times vec (in,). ValueError on shape mismatch."""
    _, width = _check_matrix(matrix, "matrix")
    if len(vec) != width:
        raise ValueError("vec length must match matrix width")
    for x in vec:
        if not math.isfinite(x):
            raise ValueError("vec must be finite")
    return [sum(row[j] * vec[j] for j in range(width)) for row in matrix]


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
        return len(self._keys)

    def append(self, key: list[float], value: list[float]) -> int:
        """Append one (k, v); evict oldest when full. Returns position."""
        if len(key) != self._dim or len(value) != self._dim:
            raise ValueError("key/value length must equal cache dim")
        for x in key + value:
            if not math.isfinite(x):
                raise ValueError("key/value must be finite")
        self._keys.append(list(key))
        self._values.append(list(value))
        if len(self._keys) > self._capacity:
            self._keys.pop(0)
            self._values.pop(0)
        return len(self._keys) - 1

    def keys(self) -> list[list[float]]:
        return [list(k) for k in self._keys]

    def values(self) -> list[list[float]]:
        return [list(v) for v in self._values]


def attention_step(
    query: list[float], keys: list[list[float]], values: list[list[float]]
) -> tuple[list[float], list[float]]:
    """Scaled dot-product attention. Returns (output, weights)."""
    if not query:
        raise ValueError("query must be non-empty")
    if not keys or not values:
        raise ValueError("keys/values must be non-empty")
    if len(keys) != len(values):
        raise ValueError("keys and values must have equal length")
    d = len(query)
    for x in query:
        if not math.isfinite(x):
            raise ValueError("query must be finite")
    for k in keys:
        if len(k) != d:
            raise ValueError("key length must match query")
        for x in k:
            if not math.isfinite(x):
                raise ValueError("keys must be finite")
    for v in values:
        if len(v) != d:
            raise ValueError("value length must match query dim")
        for x in v:
            if not math.isfinite(x):
                raise ValueError("values must be finite")
    scale = 1.0 / math.sqrt(d)
    scores = [sum(query[j] * k[j] for j in range(d)) * scale for k in keys]
    weights = softmax(scores)
    out = [0.0] * d
    for w, v in zip(weights, values):
        for j in range(d):
            out[j] += w * v[j]
    return out, weights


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


def _check_model(embed, Wq, Wk, Wv, Wo) -> int:
    vocab, d = _check_matrix(embed, "embed")
    for name, w in (("Wq", Wq), ("Wk", Wk), ("Wv", Wv), ("Wo", Wo)):
        rows, cols = _check_matrix(w, name)
        if rows != d or cols != d:
            raise ValueError(f"{name} must be {d}x{d}")
    return d


class CachedDecoder:
    """Single-head causal decoder with a KV cache and tied LM head."""

    def __init__(
        self,
        embed: list[list[float]],
        Wq: list[list[float]],
        Wk: list[list[float]],
        Wv: list[list[float]],
        Wo: list[list[float]],
        max_len: int = 128,
    ) -> None:
        d = _check_model(embed, Wq, Wk, Wv, Wo)
        if max_len <= 0:
            raise ValueError("max_len must be > 0")
        self._embed = [list(r) for r in embed]
        self._Wq = [list(r) for r in Wq]
        self._Wk = [list(r) for r in Wk]
        self._Wv = [list(r) for r in Wv]
        self._Wo = [list(r) for r in Wo]
        self._cache = KVCache(max_len, d)

    def reset(self) -> None:
        self._cache = KVCache(self._cache._capacity, self._cache._dim)

    def step(self, token_id: int) -> list[float]:
        if not isinstance(token_id, int) or isinstance(token_id, bool):
            raise ValueError("token_id must be an int")
        if token_id < 0 or token_id >= len(self._embed):
            raise ValueError("token_id out of range")
        e = self._embed[token_id]
        q = matvec(self._Wq, e)
        k = matvec(self._Wk, e)
        v = matvec(self._Wv, e)
        self._cache.append(k, v)
        attn, _ = attention_step(q, self._cache.keys(), self._cache.values())
        out = matvec(self._Wo, attn)
        return matvec(self._embed, out)

    @property
    def cache_len(self) -> int:
        return len(self._cache)


def decode_uncached(
    tokens: list[int],
    embed: list[list[float]],
    Wq: list[list[float]],
    Wk: list[list[float]],
    Wv: list[list[float]],
    Wo: list[list[float]],
) -> list[list[float]]:
    """Reference (no cache): per-position logits recomputed from scratch."""
    d = _check_model(embed, Wq, Wk, Wv, Wo)
    if not tokens:
        raise ValueError("tokens must be non-empty")
    for t in tokens:
        if not isinstance(t, int) or isinstance(t, bool) or t < 0 or t >= len(embed):
            raise ValueError("token id out of range")
    qs, ks, vs = [], [], []
    for t in tokens:
        e = embed[t]
        qs.append(matvec(Wq, e))
        ks.append(matvec(Wk, e))
        vs.append(matvec(Wv, e))
    result = []
    for i in range(len(tokens)):
        attn, _ = attention_step(qs[i], ks[: i + 1], vs[: i + 1])
        out = matvec(Wo, attn)
        result.append(matvec(embed, out))
    return result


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
    """Greedy/sampled generation with a fresh CachedDecoder."""
    _check_model(embed, Wq, Wk, Wv, Wo)
    if not prompt:
        raise ValueError("prompt must be non-empty")
    if max_new_tokens < 0:
        raise ValueError("max_new_tokens must be >= 0")
    decoder = CachedDecoder(
        embed, Wq, Wk, Wv, Wo, max_len=len(prompt) + max_new_tokens
    )
    rng = random.Random(seed)
    out_tokens = list(prompt)
    logits = None
    for t in prompt:
        logits = decoder.step(t)
    for _ in range(max_new_tokens):
        nxt = sample_token(logits, temperature, top_k, top_p, rng)
        out_tokens.append(nxt)
        logits = decoder.step(nxt)
    return out_tokens


def _round_half_away(x: float) -> int:
    if x >= 0:
        return int(math.floor(x + 0.5))
    return int(math.ceil(x - 0.5))


def quantize_symmetric_int8(
    matrix: list[list[float]],
) -> tuple[list[list[int]], list[float]]:
    """Per-row symmetric INT8 quantization (see starter docstring)."""
    _check_matrix(matrix, "matrix")
    q: list[list[int]] = []
    scales: list[float] = []
    for row in matrix:
        maxabs = max(abs(x) for x in row)
        scale = maxabs / 127 if maxabs > 0 else 1.0
        scales.append(scale)
        qrow = []
        for x in row:
            v = _round_half_away(x / scale)
            v = max(-127, min(127, v))
            qrow.append(v)
        q.append(qrow)
    return q, scales


def dequantize_int8(
    q: list[list[int]], scales: list[float]
) -> list[list[float]]:
    """Inverse of quantize_symmetric_int8. ValueError on shape/scale issues."""
    if not q:
        raise ValueError("q must be non-empty")
    if len(scales) != len(q):
        raise ValueError("scales length must match q rows")
    for s in scales:
        if not math.isfinite(s) or s <= 0:
            raise ValueError("scales must be positive and finite")
    out = []
    for row, s in zip(q, scales):
        if not row:
            raise ValueError("q rows must be non-empty")
        orow = []
        for v in row:
            if not isinstance(v, int) or isinstance(v, bool):
                raise ValueError("q entries must be ints")
            if v < -127 or v > 127:
                raise ValueError("q entries must be in [-127,127]")
            orow.append(v * s)
        out.append(orow)
    return out


def quantized_matvec(
    q: list[list[int]], scales: list[float], vec: list[float]
) -> list[float]:
    """INT8 matvec via on-the-fly dequantization."""
    deq = dequantize_int8(q, scales)
    return matvec(deq, vec)
