"""Lesson 17-01: Entropy, canonical Huffman coding, and bit packing.

Wire format (see README section 2.4):

    offset 0: original_length  u32 big-endian
    offset 4: alphabet_size    u16 big-endian
    offset 6: alphabet_size entries, symbol ascending, each
              (symbol u8, code_length u8)
    then:     canonical-code bitstream, MSB-first, zero-padded final byte
"""

from __future__ import annotations

import heapq
import math
import struct
from collections import Counter
from typing import Mapping

_HEADER = struct.Struct(">IH")  # original_length u32 BE, alphabet_size u16 BE


# ---------------------------------------------------------------------------
# Entropy and frequencies
# ---------------------------------------------------------------------------


def symbol_frequencies(data: bytes) -> Counter[int]:
    """Return the byte histogram of ``data``."""
    return Counter(data)


def shannon_entropy_bits(data: bytes) -> float:
    """Empirical Shannon entropy of the byte distribution, in bits/symbol.

    H = -sum(p * log2(p)) over byte frequencies. Empty data has entropy 0.0.
    """
    n = len(data)
    if n == 0:
        return 0.0
    entropy = 0.0
    for count in Counter(data).values():
        p = count / n
        entropy -= p * math.log2(p)
    return entropy


def kraft_sum(code_lengths: Mapping[int, int]) -> float:
    """Kraft sum ``sum(2**-length)`` over a code-length table."""
    return sum(2.0 ** -length for length in code_lengths.values())


# ---------------------------------------------------------------------------
# Huffman code lengths and canonical codes
# ---------------------------------------------------------------------------

# A Huffman tree node is either a leaf (an int symbol) or an internal node
# (left, right) tuple of two nodes.


def build_code_lengths(freqs: Mapping[int, int]) -> dict[int, int]:
    """Huffman code lengths for a frequency table, via a ``heapq`` merge.

    Tie-breaking is deterministic: heap entries are ordered by
    ``(frequency, minimum symbol in subtree, insertion sequence)``.
    Subtrees always have disjoint leaf sets, so their minimum symbols are
    distinct and the comparison never reaches the tree payload.

    Empty input (or no positive frequencies) yields ``{}``; a single symbol
    is assigned length 1 by convention.
    """
    items = [(sym, freq) for sym, freq in freqs.items() if freq > 0]
    if not items:
        return {}
    if len(items) == 1:
        return {items[0][0]: 1}

    # Heap entries: (frequency, min_symbol_in_subtree, seq, node).
    heap: list[tuple[int, int, int, object]] = []
    seq = 0
    for sym, freq in sorted(items):
        heapq.heappush(heap, (freq, sym, seq, sym))
        seq += 1

    while len(heap) > 1:
        freq_left, min_left, _, left = heapq.heappop(heap)
        freq_right, min_right, _, right = heapq.heappop(heap)
        merged = (freq_left + freq_right, min(min_left, min_right), seq, (left, right))
        seq += 1
        heapq.heappush(heap, merged)

    root = heap[0][3]
    lengths: dict[int, int] = {}

    def walk(node: object, depth: int) -> None:
        if isinstance(node, int):
            lengths[node] = depth
        else:
            left, right = node  # type: ignore[misc]
            walk(left, depth + 1)
            walk(right, depth + 1)

    walk(root, 0)
    return lengths


def canonical_codes(lengths: Mapping[int, int]) -> dict[int, tuple[int, int]]:
    """Assign canonical codewords ``symbol -> (code, length)`` from lengths.

    Symbols are sorted by ``(length, symbol)``; codes count upward from 0,
    shifting left whenever the length increases. Raises ``ValueError`` for
    non-positive lengths or lengths whose Kraft sum exceeds 1 (no valid
    prefix code exists).
    """
    codes: dict[int, tuple[int, int]] = {}
    ordered = sorted(lengths.items(), key=lambda item: (item[1], item[0]))
    code = 0
    prev_length: int | None = None
    for symbol, length in ordered:
        if length < 1:
            raise ValueError(f"code length must be >= 1, got {length} for symbol {symbol}")
        if prev_length is None:
            code = 0
        else:
            code += 1
            if length > prev_length:
                code <<= length - prev_length
        if code >> length:
            raise ValueError("code lengths violate Kraft's inequality (sum > 1)")
        codes[symbol] = (code, length)
        prev_length = length
    return codes


# ---------------------------------------------------------------------------
# Bit streams (MSB-first)
# ---------------------------------------------------------------------------


class BitWriter:
    """Accumulates variable-width fields MSB-first into bytes."""

    def __init__(self) -> None:
        self._bytes = bytearray()
        self._pending = 0  # bits not yet flushed into _bytes, right-aligned
        self._pending_bits = 0

    def write_bits(self, value: int, count: int) -> None:
        """Append the low ``count`` bits of ``value``, most-significant first.

        Raises ``ValueError`` if ``count < 0`` or ``value`` does not fit in
        ``count`` bits (``0 <= value < 2**count``).
        """
        if count < 0:
            raise ValueError(f"bit count must be >= 0, got {count}")
        if not 0 <= value < (1 << count):
            raise ValueError(f"value {value} does not fit in {count} bits")
        if count == 0:
            return
        self._pending = (self._pending << count) | value
        self._pending_bits += count
        while self._pending_bits >= 8:
            shift = self._pending_bits - 8
            self._bytes.append((self._pending >> shift) & 0xFF)
            self._pending_bits -= 8
            self._pending &= (1 << shift) - 1 if shift else 0

    @property
    def bit_length(self) -> int:
        """Total bits written so far (including a pending partial byte)."""
        return len(self._bytes) * 8 + self._pending_bits

    def tell(self) -> int:
        """Bits written so far; alias for :attr:`bit_length`."""
        return self.bit_length

    def to_bytes(self) -> bytes:
        """Packed bytes; a final partial byte is zero-padded on the right.

        Does not mutate the writer, so more bits may be written afterwards.
        """
        out = bytearray(self._bytes)
        if self._pending_bits:
            out.append((self._pending << (8 - self._pending_bits)) & 0xFF)
        return bytes(out)


class BitReader:
    """Reads variable-width fields MSB-first from a bytes object."""

    def __init__(self, data: bytes) -> None:
        self._data = bytes(data)
        self._pos = 0  # bits consumed so far

    def read_bits(self, count: int) -> int:
        """Read ``count`` bits MSB-first.

        Raises ``ValueError`` for a negative count and ``EOFError`` (without
        consuming anything) if fewer than ``count`` bits remain.
        """
        if count < 0:
            raise ValueError(f"bit count must be >= 0, got {count}")
        if count > self.bits_remaining:
            raise EOFError(
                f"requested {count} bits but only {self.bits_remaining} remain"
            )
        result = 0
        for _ in range(count):
            byte = self._data[self._pos // 8]
            bit = (byte >> (7 - (self._pos % 8))) & 1
            result = (result << 1) | bit
            self._pos += 1
        return result

    @property
    def bits_remaining(self) -> int:
        return len(self._data) * 8 - self._pos

    @property
    def bits_consumed(self) -> int:
        return self._pos

    def tell(self) -> int:
        """Bits consumed so far; alias for :attr:`bits_consumed`."""
        return self._pos


# ---------------------------------------------------------------------------
# compress / decompress wire format
# ---------------------------------------------------------------------------


def compress(data: bytes) -> bytes:
    """Encode ``data`` as header + canonical Huffman bitstream (see module doc)."""
    freqs = symbol_frequencies(data)
    lengths = build_code_lengths(freqs)
    codes = canonical_codes(lengths)

    out = bytearray(_HEADER.pack(len(data), len(lengths)))
    for symbol in sorted(lengths):
        out += bytes((symbol, lengths[symbol]))

    writer = BitWriter()
    for byte in data:
        code, nbits = codes[byte]
        writer.write_bits(code, nbits)
    out += writer.to_bytes()
    return bytes(out)


def decompress(blob: bytes) -> bytes:
    """Decode a blob produced by :func:`compress`.

    Raises ``ValueError`` on a truncated header or stream and on invalid
    codewords. Trailing padding bits in the final byte are ignored.
    """
    if len(blob) < _HEADER.size:
        raise ValueError("truncated header: shorter than 6 bytes")
    original_length, alphabet_size = _HEADER.unpack_from(blob)
    entries_end = _HEADER.size + 2 * alphabet_size
    if len(blob) < entries_end:
        raise ValueError("truncated header: code-length entries missing")

    lengths: dict[int, int] = {}
    offset = _HEADER.size
    for _ in range(alphabet_size):
        symbol = blob[offset]
        length = blob[offset + 1]
        if symbol in lengths:
            raise ValueError(f"duplicate symbol {symbol} in header")
        lengths[symbol] = length
        offset += 2

    if original_length == 0:
        return b""
    if not lengths:
        raise ValueError("non-empty data with empty alphabet in header")

    codes = canonical_codes(lengths)  # may raise ValueError on bad lengths
    decode_map = {(code, length): symbol for symbol, (code, length) in codes.items()}
    max_length = max(lengths.values())

    reader = BitReader(blob[entries_end:])
    out = bytearray()
    code = 0
    cur_length = 0
    while len(out) < original_length:
        try:
            bit = reader.read_bits(1)
        except EOFError as exc:
            raise ValueError("truncated bitstream") from exc
        code = (code << 1) | bit
        cur_length += 1
        symbol = decode_map.get((code, cur_length))
        if symbol is not None:
            out.append(symbol)
            code = 0
            cur_length = 0
        elif cur_length > max_length:
            raise ValueError("invalid codeword in bitstream")
    return bytes(out)
