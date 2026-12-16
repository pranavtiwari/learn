"""Lesson 17-02: LZ77 hash-chain tokenization and a mini-LZ4 block codec (starter).

Wire format (see README section 2.3): each sequence is a token byte
(high nibble = literal length, low nibble = match_length - 4, 15 escapes to
extension bytes), literals, then -- when input remains -- a 2-byte
little-endian offset followed by match-length extension bytes. The final
sequence is literals-only; empty input encodes as b"\\x00".
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Token:
    """One LZ77 sequence: a literal run followed by at most one match."""

    literals: bytes
    offset: int = 0
    match_length: int = 0


def tokenize(
    data: bytes,
    window_size: int = 4096,
    min_match: int = 4,
    max_match: int = 4096,
    max_chain: int = 32,
) -> list[Token]:
    """Split ``data`` into literal/match tokens via hash-chain search.

    Raises ``ValueError`` for window_size outside 1..65535, min_match < 4,
    max_chain < 1, or max_match < min_match.
    """
    raise NotImplementedError("TODO: implement tokenize")


def compress(data: bytes, window_size: int = 4096, max_chain: int = 32) -> bytes:
    """Encode ``data`` as a mini-LZ4 block (see module docstring)."""
    raise NotImplementedError("TODO: implement compress")


def decompress(blob: bytes) -> bytes:
    """Decode a mini-LZ4 block, raising ``ValueError`` on corrupt input."""
    raise NotImplementedError("TODO: implement decompress")
