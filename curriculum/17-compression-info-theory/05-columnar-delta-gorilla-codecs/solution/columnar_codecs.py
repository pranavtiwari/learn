"""Lesson 17-05: varint/zigzag, delta, FOR, and Gorilla column codecs."""

from __future__ import annotations

import struct
from typing import Sequence

_UINT64_MAX = (1 << 64) - 1
_INT64_MIN = -(1 << 63)
_INT64_MAX = (1 << 63) - 1


def encode_uvarint(value: int) -> bytes:
    """Unsigned LEB128 encoding; ``0 <= value < 2**64`` else ``ValueError``."""
    if not 0 <= value <= _UINT64_MAX:
        raise ValueError(f"value {value} outside unsigned 64-bit range")
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def decode_uvarint(data: bytes, offset: int = 0) -> tuple[int, int]:
    """Decode at ``offset``; return ``(value, next_offset)``."""
    if not 0 <= offset <= len(data):
        raise ValueError(f"offset {offset} outside data of length {len(data)}")
    value = 0
    shift = 0
    pos = offset
    for _ in range(10):
        if pos >= len(data):
            raise ValueError("truncated uvarint")
        byte = data[pos]
        pos += 1
        if shift == 63 and byte > 1:
            raise ValueError("uvarint overflows 64 bits")
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            if value > _UINT64_MAX:
                raise ValueError("uvarint overflows 64 bits")
            return value, pos
        shift += 7
    raise ValueError("uvarint exceeds 10 bytes (64-bit overflow)")


def _zigzag_encode(value: int) -> int:
    return (value << 1) ^ (value >> 63)


def _zigzag_decode(value: int) -> int:
    return (value >> 1) ^ -(value & 1)


def encode_svarint(value: int) -> bytes:
    """Zigzag + LEB128; signed 64-bit range else ``ValueError``."""
    if not _INT64_MIN <= value <= _INT64_MAX:
        raise ValueError(f"value {value} outside signed 64-bit range")
    return encode_uvarint(_zigzag_encode(value))


def decode_svarint(data: bytes, offset: int = 0) -> tuple[int, int]:
    """Decode a zigzag varint at ``offset``; return ``(value, next_offset)``."""
    value, nxt = decode_uvarint(data, offset)
    return _zigzag_decode(value), nxt


def delta_encode(values: Sequence[int]) -> list[int]:
    """First value verbatim, then successive differences."""
    vals = list(values)
    if not vals:
        return []
    return [vals[0]] + [b - a for a, b in zip(vals, vals[1:])]


def delta_decode(encoded: Sequence[int]) -> list[int]:
    """Invert :func:`delta_encode` by prefix summation."""
    out: list[int] = []
    for d in encoded:
        out.append(d if not out else out[-1] + d)
    return out


def delta_delta_encode(values: Sequence[int]) -> list[int]:
    """``[first, first_diff, diff_of_diffs...]`` second-order differencing."""
    vals = list(values)
    if len(vals) <= 1:
        return vals
    diffs = [b - a for a, b in zip(vals, vals[1:])]
    return [vals[0], diffs[0]] + [
        b - a for a, b in zip(diffs, diffs[1:])
    ]


def delta_delta_decode(encoded: Sequence[int]) -> list[int]:
    """Invert :func:`delta_delta_encode`."""
    enc = list(encoded)
    if len(enc) <= 1:
        return enc
    diffs = [enc[1]]
    for dd in enc[2:]:
        diffs.append(diffs[-1] + dd)
    vals = [enc[0]]
    for d in diffs:
        vals.append(vals[-1] + d)
    return vals


def frame_of_reference_encode(values: Sequence[int]) -> bytes:
    """FOR format: uvarint count, svarint base, 1-byte width, LSB-first payload."""
    vals = list(values)
    if not vals:
        return encode_uvarint(0) + encode_svarint(0) + b"\x00"
    base = min(vals)
    max_offset = max(vals) - base
    if max_offset > _UINT64_MAX:
        raise ValueError("value range exceeds 64 bits")
    width = max_offset.bit_length()
    out = bytearray()
    out += encode_uvarint(len(vals))
    out += encode_svarint(base)
    out.append(width)
    if width == 0:
        return bytes(out)
    acc = 0
    nbits = 0
    for v in vals:
        acc |= (v - base) << nbits
        nbits += width
        while nbits >= 8:
            out.append(acc & 0xFF)
            acc >>= 8
            nbits -= 8
    if nbits:
        out.append(acc & 0xFF)
    return bytes(out)


def frame_of_reference_decode(data: bytes) -> list[int]:
    """Invert :func:`frame_of_reference_encode`."""
    count, pos = decode_uvarint(data, 0)
    base, pos = decode_svarint(data, pos)
    if pos >= len(data):
        raise ValueError("truncated FOR header: missing bit width")
    width = data[pos]
    pos += 1
    if width > 64:
        raise ValueError(f"FOR bit width {width} exceeds 64")
    if count == 0:
        return []
    needed = (count * width + 7) // 8
    if pos + needed > len(data):
        raise ValueError("truncated FOR payload")
    if width == 0:
        return [base] * count
    out: list[int] = []
    acc = 0
    nbits = 0
    cursor = pos
    mask = (1 << width) - 1
    for _ in range(count):
        while nbits < width:
            acc |= data[cursor] << nbits
            cursor += 1
            nbits += 8
        out.append(base + (acc & mask))
        acc >>= width
        nbits -= width
    return out


class _BitWriter:
    def __init__(self) -> None:
        self._bytes = bytearray()
        self._pending = 0
        self._pending_bits = 0

    def write_bits(self, value: int, count: int) -> None:
        if count < 0 or not 0 <= value < (1 << count):
            raise ValueError(f"value {value} does not fit in {count} bits")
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


class _BitReader:
    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0

    def read_bits(self, count: int) -> int:
        if self._pos + count > len(self._data) * 8:
            raise ValueError("truncated gorilla bitstream")
        value = 0
        for _ in range(count):
            byte = self._data[self._pos >> 3]
            value = (value << 1) | ((byte >> (7 - (self._pos & 7))) & 1)
            self._pos += 1
        return value


def _float_bits(value: float) -> int:
    return struct.unpack(">Q", struct.pack(">d", float(value)))[0]


def _bits_float(bits: int) -> float:
    return struct.unpack(">d", struct.pack(">Q", bits))[0]


def gorilla_encode(values: Sequence[float]) -> bytes:
    """Gorilla XOR encoding: uvarint count, then MSB-first bitstream."""
    vals = list(values)
    out = bytearray(encode_uvarint(len(vals)))
    if not vals:
        return bytes(out)
    bits = _BitWriter()
    prev = _float_bits(vals[0])
    bits.write_bits(prev, 64)
    prev_lead: int | None = None
    prev_trail = 0
    for v in vals[1:]:
        cur = _float_bits(v)
        xor = prev ^ cur
        if xor == 0:
            bits.write_bits(0, 1)
        else:
            lead = 64 - xor.bit_length()
            trail = (xor & -xor).bit_length() - 1
            bits.write_bits(1, 1)
            if (
                prev_lead is not None
                and lead >= prev_lead
                and trail >= prev_trail
            ):
                bits.write_bits(0, 1)
                bits.write_bits(xor >> prev_trail, 64 - prev_lead - prev_trail)
            else:
                bits.write_bits(1, 1)
                lead_c = min(lead, 31)
                meaningful = 64 - lead_c - trail
                bits.write_bits(lead_c, 5)
                bits.write_bits(meaningful - 1, 6)
                bits.write_bits(xor >> trail, meaningful)
                prev_lead, prev_trail = lead_c, trail
        prev = cur
    return bytes(out) + bits.to_bytes()


def gorilla_decode(data: bytes) -> list[float]:
    """Invert :func:`gorilla_encode`; empty blob raises ``ValueError``."""
    if not data:
        raise ValueError("empty gorilla stream")
    count, pos = decode_uvarint(data, 0)
    if count == 0:
        return []
    reader = _BitReader(data[pos:])
    prev = reader.read_bits(64)
    out = [_bits_float(prev)]
    prev_lead: int | None = None
    prev_trail = 0
    for _ in range(count - 1):
        if reader.read_bits(1) == 0:
            out.append(_bits_float(prev))
            continue
        if reader.read_bits(1) == 0:
            if prev_lead is None:
                raise ValueError("gorilla reuse branch without a prior window")
            width = 64 - prev_lead - prev_trail
            xor = reader.read_bits(width) << prev_trail
        else:
            lead = reader.read_bits(5)
            meaningful = reader.read_bits(6) + 1
            if meaningful > 64 - lead:
                raise ValueError("gorilla meaningful width overflows 64 bits")
            xor = reader.read_bits(meaningful) << (64 - lead - meaningful)
            trail = 64 - lead - meaningful
            prev_lead, prev_trail = lead, trail
        prev ^= xor
        out.append(_bits_float(prev))
    return out


def encode_int_column(values: Sequence[int]) -> bytes:
    """Uvarint count + signed varints of the delta-of-delta stream."""
    vals = list(values)
    out = bytearray(encode_uvarint(len(vals)))
    for d in delta_delta_encode(vals):
        out += encode_svarint(d)
    return bytes(out)


def decode_int_column(data: bytes) -> list[int]:
    """Invert :func:`encode_int_column`."""
    count, pos = decode_uvarint(data, 0)
    encoded: list[int] = []
    for _ in range(count):
        value, pos = decode_svarint(data, pos)
        encoded.append(value)
    return delta_delta_decode(encoded)
