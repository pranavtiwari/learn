"""Lesson 17-04: BWT + MTF + zero-run RLE + Huffman mini-bzip2 (starter).

Wire format (see README section 2.3): primary index u32 BE, RLE token count
u32 BE, 257 Huffman code-length bytes (tokens 0..256), then the MSB-first
canonical-code bitstream.
"""

from __future__ import annotations

from typing import Sequence


def bwt_encode(data: bytes) -> tuple[bytes, int]:
    """Return ``(last_column, primary_index)`` by sorting rotations of ``data``."""
    raise NotImplementedError("TODO: implement bwt_encode")


def bwt_decode(last_column: bytes, primary_index: int) -> bytes:
    """Invert :func:`bwt_encode` via the LF-mapping.

    Raises ``ValueError`` if ``primary_index`` is outside the block.
    """
    raise NotImplementedError("TODO: implement bwt_decode")


def mtf_encode(data: bytes) -> list[int]:
    """Move-to-front indices for ``data`` over the initial list 0..255."""
    raise NotImplementedError("TODO: implement mtf_encode")


def mtf_decode(indices: Sequence[int]) -> bytes:
    """Invert :func:`mtf_encode`; indices must be in 0..255."""
    raise NotImplementedError("TODO: implement mtf_decode")


def rle_encode(indices: Sequence[int]) -> list[int]:
    """Encode MTF indices: 0=RUNA, 1=RUNB, token ``v+1`` for non-zero index ``v``."""
    raise NotImplementedError("TODO: implement rle_encode")


def rle_decode(tokens: Sequence[int]) -> list[int]:
    """Invert :func:`rle_encode`; tokens must be in 0..256."""
    raise NotImplementedError("TODO: implement rle_decode")


def compress(data: bytes) -> bytes:
    """Compress with the BWT -> MTF -> RLE -> Huffman pipeline."""
    raise NotImplementedError("TODO: implement compress")


def decompress(blob: bytes) -> bytes:
    """Invert :func:`compress`, raising ``ValueError`` on corrupt input."""
    raise NotImplementedError("TODO: implement decompress")
