"""Lesson 17-05: varint/zigzag, delta, FOR, and Gorilla column codecs (starter)."""

from __future__ import annotations

from typing import Sequence


def encode_uvarint(value: int) -> bytes:
    """Unsigned LEB128 encoding; ``0 <= value < 2**64`` else ``ValueError``."""
    raise NotImplementedError("TODO: implement encode_uvarint")


def decode_uvarint(data: bytes, offset: int = 0) -> tuple[int, int]:
    """Decode at ``offset``; return ``(value, next_offset)``."""
    raise NotImplementedError("TODO: implement decode_uvarint")


def encode_svarint(value: int) -> bytes:
    """Zigzag + LEB128; signed 64-bit range else ``ValueError``."""
    raise NotImplementedError("TODO: implement encode_svarint")


def decode_svarint(data: bytes, offset: int = 0) -> tuple[int, int]:
    """Decode a zigzag varint at ``offset``; return ``(value, next_offset)``."""
    raise NotImplementedError("TODO: implement decode_svarint")


def delta_encode(values: Sequence[int]) -> list[int]:
    """First value verbatim, then successive differences."""
    raise NotImplementedError("TODO: implement delta_encode")


def delta_decode(encoded: Sequence[int]) -> list[int]:
    """Invert :func:`delta_encode` by prefix summation."""
    raise NotImplementedError("TODO: implement delta_decode")


def delta_delta_encode(values: Sequence[int]) -> list[int]:
    """``[first, first_diff, diff_of_diffs...]`` second-order differencing."""
    raise NotImplementedError("TODO: implement delta_delta_encode")


def delta_delta_decode(encoded: Sequence[int]) -> list[int]:
    """Invert :func:`delta_delta_encode`."""
    raise NotImplementedError("TODO: implement delta_delta_decode")


def frame_of_reference_encode(values: Sequence[int]) -> bytes:
    """FOR format: uvarint count, svarint base, 1-byte width, LSB-first payload."""
    raise NotImplementedError("TODO: implement frame_of_reference_encode")


def frame_of_reference_decode(data: bytes) -> list[int]:
    """Invert :func:`frame_of_reference_encode`."""
    raise NotImplementedError("TODO: implement frame_of_reference_decode")


def gorilla_encode(values: Sequence[float]) -> bytes:
    """Gorilla XOR encoding: uvarint count, then MSB-first bitstream."""
    raise NotImplementedError("TODO: implement gorilla_encode")


def gorilla_decode(data: bytes) -> list[float]:
    """Invert :func:`gorilla_encode`; empty blob raises ``ValueError``."""
    raise NotImplementedError("TODO: implement gorilla_decode")


def encode_int_column(values: Sequence[int]) -> bytes:
    """Uvarint count + signed varints of the delta-of-delta stream."""
    raise NotImplementedError("TODO: implement encode_int_column")


def decode_int_column(data: bytes) -> list[int]:
    """Invert :func:`encode_int_column`."""
    raise NotImplementedError("TODO: implement decode_int_column")
