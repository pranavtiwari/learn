"""Lesson 17-02: LZ77 hash-chain tokenization and a mini-LZ4 block codec.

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

    Positions are indexed by their next 4 bytes; each bucket is a chain
    (newest first) linked through a ``prev`` array. At most ``max_chain``
    candidates inside the sliding window are probed per position and the
    longest match wins. Match extension compares against the original
    ``data``, so matches longer than their offset (overlapping copies)
    are found naturally.

    Raises ``ValueError`` for window_size outside 1..65535, min_match < 4,
    max_chain < 1, or max_match < min_match.
    """
    if not 1 <= window_size <= 65535:
        raise ValueError(f"window_size must be in 1..65535, got {window_size}")
    if min_match < 4:
        raise ValueError(f"min_match must be >= 4, got {min_match}")
    if max_chain < 1:
        raise ValueError(f"max_chain must be >= 1, got {max_chain}")
    if max_match < min_match:
        raise ValueError(f"max_match ({max_match}) < min_match ({min_match})")

    n = len(data)
    if n == 0:
        return []

    heads: dict[bytes, int] = {}
    prev: list[int] = [-1] * n

    def insert(p: int) -> None:
        seq = data[p : p + 4]
        prev[p] = heads.get(seq, -1)
        heads[seq] = p

    tokens: list[Token] = []
    pos = 0
    anchor = 0
    while pos + 4 <= n:
        cand = heads.get(data[pos : pos + 4], -1)
        best_len = 0
        best_off = 0
        probes = 0
        while cand != -1 and pos - cand <= window_size and probes < max_chain:
            length = 4
            while (
                pos + length < n
                and length < max_match
                and data[cand + length] == data[pos + length]
            ):
                length += 1
            if length > best_len:
                best_len, best_off = length, pos - cand
            cand = prev[cand]
            probes += 1
        if best_len >= min_match:
            tokens.append(Token(data[anchor:pos], best_off, best_len))
            for p in range(pos, min(pos + best_len, n - 3)):
                insert(p)
            pos += best_len
            anchor = pos
        else:
            insert(pos)
            pos += 1
    if anchor < n or not tokens or tokens[-1].match_length != 0:
        tokens.append(Token(data[anchor:], 0, 0))
    return tokens


def _write_length_extensions(out: bytearray, length: int) -> None:
    """Append 255-chain extension bytes for the part of ``length`` past 15."""
    remaining = length - 15
    while remaining >= 255:
        out.append(255)
        remaining -= 255
    out.append(remaining)


def compress(data: bytes, window_size: int = 4096, max_chain: int = 32) -> bytes:
    """Encode ``data`` as a mini-LZ4 block (see module docstring)."""
    tokens = tokenize(data, window_size=window_size, max_chain=max_chain)
    if not tokens:
        return b"\x00"
    out = bytearray()
    for token in tokens:
        lit_len = len(token.literals)
        match_code = token.match_length - 4 if token.match_length else 0
        out.append(
            (min(lit_len, 15) << 4) | (min(match_code, 15) if token.match_length else 0)
        )
        if lit_len >= 15:
            _write_length_extensions(out, lit_len)
        out += token.literals
        if token.match_length:
            out += token.offset.to_bytes(2, "little")
            if match_code >= 15:
                _write_length_extensions(out, match_code)
    return bytes(out)


def decompress(blob: bytes) -> bytes:
    """Decode a mini-LZ4 block, raising ``ValueError`` on corrupt input."""
    if not blob:
        raise ValueError("empty compressed block")
    out = bytearray()
    pos = 0
    n = len(blob)

    def read_extended(nibble: int) -> int:
        nonlocal pos
        length = nibble
        if nibble == 15:
            while True:
                if pos >= n:
                    raise ValueError("truncated length extension")
                extra = blob[pos]
                pos += 1
                length += extra
                if extra < 255:
                    break
        return length

    ended_with_literals = False
    while pos < n:
        ended_with_literals = False
        token = blob[pos]
        pos += 1
        lit_len = read_extended(token >> 4)
        if pos + lit_len > n:
            raise ValueError("truncated literals")
        out += blob[pos : pos + lit_len]
        pos += lit_len
        if pos >= n:
            if token & 0x0F:
                raise ValueError("non-zero match nibble in final literals-only sequence")
            ended_with_literals = True
            break  # final literals-only sequence
        if pos + 2 > n:
            raise ValueError("truncated offset")
        offset = int.from_bytes(blob[pos : pos + 2], "little")
        pos += 2
        if offset == 0 or offset > len(out):
            raise ValueError(f"invalid match offset {offset}")
        match_len = read_extended(token & 0x0F) + 4
        for _ in range(match_len):
            out.append(out[-offset])
    if not ended_with_literals:
        raise ValueError("missing final literals-only sequence")
    return bytes(out)
