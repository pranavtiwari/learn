"""Lesson 17-03: integer arithmetic coding and byte-oriented rANS.

Both coders take a raw frequency table ``freqs`` mapping byte values to
positive counts. rANS streams are: 4-byte little-endian final state, then
renormalization bytes in reverse emission order (see README section 2.2).
"""

from __future__ import annotations

import math
from bisect import bisect_right
from typing import Mapping

RANS_PROB_BITS = 12
RANS_TOTAL = 1 << RANS_PROB_BITS
RANS_L = 1 << 23

_TOP = 1 << 32
_HALF = 1 << 31
_QTR = 1 << 30
_THREE_QTR = 3 * _QTR
_MASK = _TOP - 1


def _checked_symbols(freqs: Mapping[int, int]) -> list[int]:
    """Positive-count symbols in ascending order, validating the table."""
    symbols: list[int] = []
    for sym in sorted(freqs):
        count = freqs[sym]
        if count < 0:
            raise ValueError(f"negative frequency for symbol {sym}: {count}")
        if count > 0:
            symbols.append(sym)
    return symbols


def normalize_frequencies(
    counts: Mapping[int, int], total: int = RANS_TOTAL
) -> dict[int, int]:
    """Scale ``counts`` to integer frequencies summing to exactly ``total``.

    Every symbol with a positive count keeps at least 1; symbols are
    distributed by largest remainder (deterministic tie-breaking).
    Raises ``ValueError`` for negative counts, a non-positive or
    non-power-of-two ``total``, or fewer slots than present symbols.
    """
    if total <= 0 or (total & (total - 1)) != 0:
        raise ValueError(f"total must be a positive power of two, got {total}")
    symbols = _checked_symbols(counts)
    if not symbols:
        return {}
    if total < len(symbols):
        raise ValueError(
            f"total {total} cannot give each of {len(symbols)} symbols a slot"
        )
    grand = sum(counts[s] for s in symbols)
    scaled: dict[int, int] = {}
    remainders: list[tuple[int, int]] = []  # (remainder, symbol)
    for sym in symbols:
        quotient, remainder = divmod(counts[sym] * total, grand)
        scaled[sym] = max(quotient, 1)
        remainders.append((remainder, sym))
    current = sum(scaled.values())
    if current < total:
        # Largest remainders first; ties go to the smaller symbol.
        for _, sym in sorted(remainders, key=lambda item: (-item[0], item[1])):
            if current >= total:
                break
            scaled[sym] += 1
            current += 1
    elif current > total:
        # The max(quotient, 1) bumps overshot: trim the largest scaled
        # entries (never below 1), preferring larger counts, then symbols.
        while current > total:
            candidates = [s for s in symbols if scaled[s] > 1]
            sym = max(candidates, key=lambda s: (scaled[s], counts[s], -s))
            scaled[sym] -= 1
            current -= 1
    return scaled


def cumulative_frequencies(freqs: Mapping[int, int]) -> dict[int, int]:
    """Map each symbol to its cumulative start offset, in ascending order."""
    starts: dict[int, int] = {}
    running = 0
    for sym in _checked_symbols(freqs):
        starts[sym] = running
        running += freqs[sym]
    return starts


def ideal_length_bits(data: bytes, freqs: Mapping[int, int]) -> float:
    """Ideal arithmetic-coding length ``-sum(log2(p))`` over ``data`` occurrences."""
    symbols = _checked_symbols(freqs)
    if not symbols:
        if data:
            raise ValueError("no symbols in frequency table")
        return 0.0
    total = sum(freqs[s] for s in symbols)
    for b in data:
        if freqs.get(b, 0) <= 0:
            raise ValueError(f"symbol {b} missing from frequency table")
    return -sum(math.log2(freqs[b] / total) for b in data)


def _model(freqs: Mapping[int, int]):
    """(symbols, starts, ends, total) for a validated frequency table."""
    symbols = _checked_symbols(freqs)
    starts = cumulative_frequencies(freqs)
    ends = {s: starts[s] + freqs[s] for s in symbols}
    return symbols, starts, ends, sum(freqs[s] for s in symbols)


def arithmetic_encode(data: bytes, freqs: Mapping[int, int]) -> bytes:
    """Encode ``data`` with 32-bit Witten-Neal-Cleary arithmetic coding."""
    symbols, starts, ends, total = _model(freqs)
    if not data:
        return b""
    if total == 0:
        raise ValueError("empty frequency table")
    if total > _QTR:
        raise ValueError(f"frequency total {total} exceeds maximum {_QTR}")
    for b in data:
        if b not in ends:
            raise ValueError(f"symbol {b} missing from frequency table")

    bits: list[int] = []
    pending = 0

    def emit(bit: int) -> None:
        nonlocal pending
        bits.append(bit)
        bits.extend([1 - bit] * pending)
        pending = 0

    low, high = 0, _MASK
    for sym in data:
        rng = high - low + 1
        high = low + (rng * ends[sym]) // total - 1
        low = low + (rng * starts[sym]) // total
        while True:
            if high < _HALF:
                emit(0)
            elif low >= _HALF:
                emit(1)
                low -= _HALF
                high -= _HALF
            elif low >= _QTR and high < _THREE_QTR:
                pending += 1
                low -= _QTR
                high -= _QTR
            else:
                break
            low = (low << 1) & _MASK
            high = ((high << 1) | 1) & _MASK
    pending += 1
    emit(0 if low < _QTR else 1)

    out = bytearray()
    for i in range(0, len(bits), 8):
        chunk = bits[i : i + 8]
        value = 0
        for bit in chunk:
            value = (value << 1) | bit
        value <<= 8 - len(chunk)
        out.append(value)
    return bytes(out)


def arithmetic_decode(blob: bytes, freqs: Mapping[int, int], length: int) -> bytes:
    """Decode ``length`` symbols produced by :func:`arithmetic_encode`."""
    if length < 0:
        raise ValueError(f"length must be >= 0, got {length}")
    if length == 0:
        return b""
    symbols, starts, ends, total = _model(freqs)
    if total == 0:
        raise ValueError("empty frequency table")
    if total > _QTR:
        raise ValueError(f"frequency total {total} exceeds maximum {_QTR}")

    cum_starts = [starts[s] for s in symbols]

    bit_iter = iter(_bits_of(blob))
    exhausted = False

    def next_bit() -> int:
        nonlocal exhausted
        if exhausted:
            return 0
        try:
            return next(bit_iter)
        except StopIteration:
            exhausted = True
            return 0

    value = 0
    for _ in range(32):
        value = ((value << 1) | next_bit()) & _MASK

    out = bytearray()
    low, high = 0, _MASK
    for _ in range(length):
        rng = high - low + 1
        cum = ((value - low + 1) * total - 1) // rng
        idx = bisect_right(cum_starts, cum) - 1
        if idx < 0:  # pragma: no cover - defensive
            raise ValueError("corrupt arithmetic stream")
        sym = symbols[idx]
        if not (starts[sym] <= cum < ends[sym]):  # pragma: no cover - defensive
            raise ValueError("corrupt arithmetic stream")
        out.append(sym)
        high = low + (rng * ends[sym]) // total - 1
        low = low + (rng * starts[sym]) // total
        while True:
            if high < _HALF:
                pass
            elif low >= _HALF:
                low -= _HALF
                high -= _HALF
                value -= _HALF
            elif low >= _QTR and high < _THREE_QTR:
                low -= _QTR
                high -= _QTR
                value -= _QTR
            else:
                break
            low = (low << 1) & _MASK
            high = ((high << 1) | 1) & _MASK
            value = ((value << 1) | next_bit()) & _MASK
    return bytes(out)


def _bits_of(blob: bytes):
    for byte in blob:
        for shift in range(7, -1, -1):
            yield (byte >> shift) & 1


def rans_encode(data: bytes, freqs: Mapping[int, int]) -> bytes:
    """Encode ``data`` with single-state byte rANS (see module docstring)."""
    normalized = normalize_frequencies(freqs, RANS_TOTAL)
    if not data:
        return RANS_L.to_bytes(4, "little")
    for b in data:
        if b not in normalized:
            raise ValueError(f"symbol {b} missing from frequency table")
    starts = cumulative_frequencies(normalized)
    x = RANS_L
    emitted: list[int] = []
    for sym in reversed(data):
        f = normalized[sym]
        x_max = ((RANS_L << 8) // RANS_TOTAL) * f
        while x >= x_max:
            emitted.append(x & 0xFF)
            x >>= 8
        x = ((x // f) << RANS_PROB_BITS) + (x % f) + starts[sym]
    return x.to_bytes(4, "little") + bytes(reversed(emitted))


def rans_decode(blob: bytes, freqs: Mapping[int, int], length: int) -> bytes:
    """Decode ``length`` symbols produced by :func:`rans_encode`."""
    if length < 0:
        raise ValueError(f"length must be >= 0, got {length}")
    if length == 0:
        return b""
    if len(blob) < 4:
        raise ValueError("truncated rANS stream: missing state")
    normalized = normalize_frequencies(freqs, RANS_TOTAL)
    starts = cumulative_frequencies(normalized)
    slot_to_symbol: dict[int, int] = {}
    for sym in sorted(normalized):
        for slot in range(starts[sym], starts[sym] + normalized[sym]):
            slot_to_symbol[slot] = sym
    x = int.from_bytes(blob[:4], "little")
    stream = blob[4:]
    pos = 0
    out = bytearray()
    for _ in range(length):
        slot = x & (RANS_TOTAL - 1)
        sym = slot_to_symbol.get(slot)
        if sym is None:  # pragma: no cover - defensive
            raise ValueError("corrupt rANS stream")
        out.append(sym)
        f = normalized[sym]
        x = f * (x >> RANS_PROB_BITS) + (slot - starts[sym])
        while x < RANS_L:
            if pos >= len(stream):
                raise ValueError("truncated rANS stream")
            x = (x << 8) | stream[pos]
            pos += 1
    if x != RANS_L or pos != len(stream):
        raise ValueError("corrupt or truncated rANS stream")
    return bytes(out)
