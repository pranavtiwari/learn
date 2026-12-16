"""Lesson 17-04: BWT + MTF + zero-run RLE + Huffman mini-bzip2.

Wire format (see README section 2.3): primary index u32 BE, RLE token count
u32 BE, 257 Huffman code-length bytes (tokens 0..256), then the MSB-first
canonical-code bitstream.
"""

from __future__ import annotations

import heapq
import struct
from collections import Counter
from typing import Sequence

_HEADER = struct.Struct(">II")
_ALPHABET = 257  # tokens 0..256
_MAX_RLE_RUN = 1 << 24


def bwt_encode(data: bytes) -> tuple[bytes, int]:
    """Return ``(last_column, primary_index)`` by sorting rotations of ``data``."""
    n = len(data)
    if n == 0:
        return b"", 0
    order = sorted(range(n), key=lambda i: data[i:] + data[:i])
    last = bytes(data[i - 1] for i in order)
    return last, order.index(0)


def bwt_decode(last_column: bytes, primary_index: int) -> bytes:
    """Invert :func:`bwt_encode` via the LF-mapping.

    Raises ``ValueError`` if ``primary_index`` is outside the block.
    """
    n = len(last_column)
    if n == 0:
        if primary_index != 0:
            raise ValueError(f"primary index {primary_index} invalid for empty block")
        return b""
    if not 0 <= primary_index < n:
        raise ValueError(f"primary index {primary_index} outside 0..{n - 1}")
    starts: dict[int, int] = {}
    for i, b in enumerate(sorted(last_column)):
        starts.setdefault(b, i)
    seen: dict[int, int] = {}
    lf: list[int] = []
    for b in last_column:
        rank = seen.get(b, 0)
        seen[b] = rank + 1
        lf.append(starts[b] + rank)
    out = bytearray(n)
    idx = primary_index
    for k in range(n - 1, -1, -1):
        out[k] = last_column[idx]
        idx = lf[idx]
    return bytes(out)


def mtf_encode(data: bytes) -> list[int]:
    """Move-to-front indices for ``data`` over the initial list 0..255."""
    table = list(range(256))
    out: list[int] = []
    for b in data:
        idx = table.index(b)
        out.append(idx)
        table.pop(idx)
        table.insert(0, b)
    return out


def mtf_decode(indices: Sequence[int]) -> bytes:
    """Invert :func:`mtf_encode`; indices must be in 0..255."""
    table = list(range(256))
    out = bytearray()
    for idx in indices:
        if not 0 <= idx < 256:
            raise ValueError(f"MTF index {idx} outside 0..255")
        b = table.pop(idx)
        table.insert(0, b)
        out.append(b)
    return bytes(out)


def rle_encode(indices: Sequence[int]) -> list[int]:
    """Encode MTF indices: 0=RUNA, 1=RUNB, token ``v+1`` for non-zero index ``v``."""
    out: list[int] = []
    i = 0
    n = len(indices)
    while i < n:
        v = indices[i]
        if not 0 <= v < 256:
            raise ValueError(f"MTF index {v} outside 0..255")
        if v != 0:
            out.append(v + 1)
            i += 1
            continue
        run = 0
        while i < n and indices[i] == 0:
            run += 1
            i += 1
        z = run
        while z > 0:
            if z % 2 == 1:
                out.append(0)  # RUNA: contributes 1 * 2^k
                z = (z - 1) // 2
            else:
                out.append(1)  # RUNB: contributes 2 * 2^k
                z = (z - 2) // 2
    return out


def rle_decode(tokens: Sequence[int]) -> list[int]:
    """Invert :func:`rle_encode`; tokens must be in 0..256."""
    out: list[int] = []
    run = 0
    power = 1
    in_run = False

    def flush() -> None:
        nonlocal run, power, in_run
        if in_run:
            out.extend([0] * run)
        run, power, in_run = 0, 1, False

    for token in tokens:
        if not 0 <= token < _ALPHABET:
            raise ValueError(f"RLE token {token} outside 0..256")
        if token <= 1:
            if power > _MAX_RLE_RUN:
                raise ValueError("excessive RLE run exponent")
            in_run = True
            run += (token + 1) * power
            if run > _MAX_RLE_RUN:
                raise ValueError("excessive RLE run length")
            power *= 2
        else:
            flush()
            out.append(token - 1)
    flush()
    return out


def _code_lengths(freqs: Counter[int]) -> dict[int, int]:
    """Huffman lengths over tokens with deterministic tie-breaking."""
    if not freqs:
        return {}
    if len(freqs) == 1:
        return {next(iter(freqs)): 1}
    # Heap entries: (frequency, minimum token in subtree, sequence, node)
    # where node is a token (int) for leaves or a (left, right) tuple.
    heap: list[tuple[int, int, int, object]] = []
    seq = 0
    for token in sorted(freqs):
        heapq.heappush(heap, (freqs[token], token, seq, token))
        seq += 1
    while len(heap) > 1:
        f1, m1, _, n1 = heapq.heappop(heap)
        f2, m2, _, n2 = heapq.heappop(heap)
        heapq.heappush(heap, (f1 + f2, min(m1, m2), seq, (n1, n2)))
        seq += 1
    lengths: dict[int, int] = {}
    stack: list[tuple[object, int]] = [(heap[0][3], 0)]
    while stack:
        node, depth = stack.pop()
        if isinstance(node, int):
            lengths[node] = depth
        else:
            left, right = node  # type: ignore[misc]
            stack.append((left, depth + 1))
            stack.append((right, depth + 1))
    return lengths


def _canonical_codes(lengths: dict[int, int]) -> dict[int, tuple[int, int]]:
    codes: dict[int, tuple[int, int]] = {}
    code = 0
    prev_len = 0
    for token, length in sorted(lengths.items(), key=lambda kv: (kv[1], kv[0])):
        code <<= length - prev_len
        codes[token] = (code, length)
        code += 1
        prev_len = length
    return codes


class _BitWriter:
    def __init__(self) -> None:
        self._bytes = bytearray()
        self._pending = 0
        self._pending_bits = 0

    def write_bits(self, value: int, count: int) -> None:
        self._pending = (self._pending << count) | value
        self._pending_bits += count
        while self._pending_bits >= 8:
            shift = self._pending_bits - 8
            self._bytes.append((self._pending >> shift) & 0xFF)
            self._pending &= (1 << shift) - 1
            self._pending_bits = shift

    def to_bytes(self) -> bytes:
        if self._pending_bits:
            return bytes(self._bytes) + bytes(
                [self._pending << (8 - self._pending_bits)]
            )
        return bytes(self._bytes)


def compress(data: bytes) -> bytes:
    """Compress with the BWT -> MTF -> RLE -> Huffman pipeline."""
    last, primary = bwt_encode(data)
    tokens = rle_encode(mtf_encode(last))
    lengths = _code_lengths(Counter(tokens))
    codes = _canonical_codes(lengths)
    length_bytes = bytes(lengths.get(t, 0) for t in range(_ALPHABET))
    writer = _BitWriter()
    for token in tokens:
        code, nbits = codes[token]
        writer.write_bits(code, nbits)
    return _HEADER.pack(primary, len(tokens)) + length_bytes + writer.to_bytes()


def decompress(blob: bytes) -> bytes:
    """Invert :func:`compress`, raising ``ValueError`` on corrupt input."""
    header_len = _HEADER.size + _ALPHABET
    if len(blob) < header_len:
        raise ValueError("truncated mini-bzip2 header")
    primary, token_count = _HEADER.unpack(blob[: _HEADER.size])
    length_bytes = blob[_HEADER.size : header_len]
    stream = blob[header_len:]
    if token_count == 0:
        if primary != 0:
            raise ValueError("non-zero primary index for empty token stream")
        if any(length_bytes):
            raise ValueError("non-zero Huffman lengths for empty token stream")
        if stream:
            raise ValueError("unexpected trailing bytes for empty token stream")
        return b""
    lengths = {t: length_bytes[t] for t in range(_ALPHABET) if length_bytes[t] > 0}
    if not lengths:
        raise ValueError("missing Huffman code lengths")
    max_len = max(lengths.values())
    kraft_sum = sum(1 << (max_len - l) for l in lengths.values())
    if kraft_sum > (1 << max_len):
        raise ValueError("oversubscribed Huffman code-length table")
    codes = _canonical_codes(lengths)
    for token, (code, nbits) in codes.items():
        if not (0 <= code < (1 << nbits)):
            raise ValueError(f"Huffman codeword out of bounds for token {token}")
    reverse = {(code, n): t for t, (code, n) in codes.items()}
    tokens: list[int] = []
    code, code_len, bit_pos = 0, 0, 0
    total_bits = len(stream) * 8
    while len(tokens) < token_count:
        if bit_pos >= total_bits:
            raise ValueError("truncated Huffman stream")
        bit = (stream[bit_pos >> 3] >> (7 - (bit_pos & 7))) & 1
        bit_pos += 1
        code = (code << 1) | bit
        code_len += 1
        token = reverse.get((code, code_len))
        if token is not None:
            tokens.append(token)
            code, code_len = 0, 0
        elif code_len >= max_len:
            raise ValueError("invalid Huffman codeword in stream")
    indices = rle_decode(tokens)
    last = mtf_decode(indices)
    return bwt_decode(last, primary)
