"""Lesson 17-01: Entropy, canonical Huffman coding, and bit packing (starter).

Wire format (see README section 2.4):

    offset 0: original_length  u32 big-endian
    offset 4: alphabet_size    u16 big-endian
    offset 6: alphabet_size entries, symbol ascending, each
              (symbol u8, code_length u8)
    then:     canonical-code bitstream, MSB-first, zero-padded final byte
"""

from __future__ import annotations

from collections import Counter
from typing import Mapping


def symbol_frequencies(data: bytes) -> Counter[int]:
    """Return the byte histogram of ``data``."""
    raise NotImplementedError("TODO: implement symbol_frequencies")


def shannon_entropy_bits(data: bytes) -> float:
    """Empirical Shannon entropy of the byte distribution, in bits/symbol.

    H = -sum(p * log2(p)) over byte frequencies. Empty data has entropy 0.0.
    """
    raise NotImplementedError("TODO: implement shannon_entropy_bits")


def kraft_sum(code_lengths: Mapping[int, int]) -> float:
    """Kraft sum ``sum(2**-length)`` over a code-length table."""
    raise NotImplementedError("TODO: implement kraft_sum")


def build_code_lengths(freqs: Mapping[int, int]) -> dict[int, int]:
    """Huffman code lengths for a frequency table, via a ``heapq`` merge.

    Tie-breaking is deterministic: heap entries are ordered by
    ``(frequency, minimum symbol in subtree, insertion sequence)``.
    Empty input yields ``{}``; a single symbol gets length 1.
    """
    raise NotImplementedError("TODO: implement build_code_lengths")


def canonical_codes(lengths: Mapping[int, int]) -> dict[int, tuple[int, int]]:
    """Assign canonical codewords ``symbol -> (code, length)`` from lengths.

    Symbols are sorted by ``(length, symbol)``; codes count upward from 0,
    shifting left whenever the length increases.
    """
    raise NotImplementedError("TODO: implement canonical_codes")


class BitWriter:
    """Accumulates variable-width fields MSB-first into bytes."""

    def __init__(self) -> None:
        self._bytes = bytearray()
        self._pending = 0
        self._pending_bits = 0

    def write_bits(self, value: int, count: int) -> None:
        """Append the low ``count`` bits of ``value``, most-significant first.

        Raises ``ValueError`` if ``count < 0`` or ``value`` does not fit in
        ``count`` bits (``0 <= value < 2**count``).
        """
        raise NotImplementedError("TODO: implement BitWriter.write_bits")

    @property
    def bit_length(self) -> int:
        """Total bits written so far (including a pending partial byte)."""
        raise NotImplementedError("TODO: implement BitWriter.bit_length")

    def tell(self) -> int:
        """Bits written so far; alias for :attr:`bit_length`."""
        raise NotImplementedError("TODO: implement BitWriter.tell")

    def to_bytes(self) -> bytes:
        """Packed bytes; a final partial byte is zero-padded on the right."""
        raise NotImplementedError("TODO: implement BitWriter.to_bytes")


class BitReader:
    """Reads variable-width fields MSB-first from a bytes object."""

    def __init__(self, data: bytes) -> None:
        self._data = bytes(data)
        self._pos = 0  # bits consumed so far

    def read_bits(self, count: int) -> int:
        """Read ``count`` bits MSB-first; ``EOFError`` if too few bits remain."""
        raise NotImplementedError("TODO: implement BitReader.read_bits")

    @property
    def bits_remaining(self) -> int:
        raise NotImplementedError("TODO: implement BitReader.bits_remaining")

    @property
    def bits_consumed(self) -> int:
        raise NotImplementedError("TODO: implement BitReader.bits_consumed")

    def tell(self) -> int:
        """Bits consumed so far; alias for :attr:`bits_consumed`."""
        raise NotImplementedError("TODO: implement BitReader.tell")


def compress(data: bytes) -> bytes:
    """Encode ``data`` as header + canonical Huffman bitstream (see module doc)."""
    raise NotImplementedError("TODO: implement compress")


def decompress(blob: bytes) -> bytes:
    """Decode a blob produced by :func:`compress`.

    Raises ``ValueError`` on a truncated header or stream and on invalid
    codewords. Trailing padding bits in the final byte are ignored.
    """
    raise NotImplementedError("TODO: implement decompress")
