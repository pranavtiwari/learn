"""Lesson 17-03: integer arithmetic coding and byte-oriented rANS (starter).

Both coders take a raw frequency table ``freqs`` mapping byte values to
positive counts. rANS streams are: 4-byte little-endian final state, then
renormalization bytes in reverse emission order (see README section 2.2).
"""

from __future__ import annotations

from typing import Mapping

RANS_PROB_BITS = 12
RANS_TOTAL = 1 << RANS_PROB_BITS
RANS_L = 1 << 23


def normalize_frequencies(
    counts: Mapping[int, int], total: int = RANS_TOTAL
) -> dict[int, int]:
    """Scale ``counts`` to integer frequencies summing to exactly ``total``.

    Every symbol with a positive count keeps at least 1; symbols are
    distributed by largest remainder (deterministic tie-breaking).
    Raises ``ValueError`` for negative counts, a non-positive or
    non-power-of-two ``total``, or fewer slots than present symbols.
    """
    raise NotImplementedError("TODO: implement normalize_frequencies")


def cumulative_frequencies(freqs: Mapping[int, int]) -> dict[int, int]:
    """Map each symbol to its cumulative start offset, in ascending order."""
    raise NotImplementedError("TODO: implement cumulative_frequencies")


def ideal_length_bits(data: bytes, freqs: Mapping[int, int]) -> float:
    """Ideal arithmetic-coding length ``-sum(log2(p))`` over ``data`` occurrences."""
    raise NotImplementedError("TODO: implement ideal_length_bits")


def arithmetic_encode(data: bytes, freqs: Mapping[int, int]) -> bytes:
    """Encode ``data`` with 32-bit Witten-Neal-Cleary arithmetic coding."""
    raise NotImplementedError("TODO: implement arithmetic_encode")


def arithmetic_decode(blob: bytes, freqs: Mapping[int, int], length: int) -> bytes:
    """Decode ``length`` symbols produced by :func:`arithmetic_encode`."""
    raise NotImplementedError("TODO: implement arithmetic_decode")


def rans_encode(data: bytes, freqs: Mapping[int, int]) -> bytes:
    """Encode ``data`` with single-state byte rANS (see module docstring)."""
    raise NotImplementedError("TODO: implement rans_encode")


def rans_decode(blob: bytes, freqs: Mapping[int, int], length: int) -> bytes:
    """Decode ``length`` symbols produced by :func:`rans_encode`."""
    raise NotImplementedError("TODO: implement rans_decode")
