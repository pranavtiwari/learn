"""Lesson 02-05: Git-inspired deltas, packfiles, fanout index, 3-way merge."""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass
from typing import Sequence

TYPE_COMMIT = 1
TYPE_TREE = 2
TYPE_BLOB = 3
TYPE_TAG = 4

_TYPE_NAMES = {1: "commit", 2: "tree", 3: "blob", 4: "tag"}
_PACK_HEADER = struct.Struct(">II")  # version, object count


@dataclass
class MergeResult:
    """Result of a three-way line merge."""

    lines: list[str]
    conflicts: int = 0

    @property
    def clean(self) -> bool:
        """True when the merge produced no conflict hunks."""
        return self.conflicts == 0


def _encode_uvarint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _decode_uvarint(
    data: bytes, pos: int, end: int | None = None
) -> tuple[int, int]:
    limit = len(data) if end is None else end
    value = 0
    shift = 0
    for _ in range(10):
        if pos >= limit:
            raise ValueError("truncated varint")
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7
    raise ValueError("varint exceeds 10 bytes")


def _emit_copy(out: bytearray, offset: int, size: int) -> None:
    while size > 0:
        chunk = min(size, 0x10000)
        opcode = 0x80
        fields = bytearray()
        off_bytes = offset.to_bytes(4, "little")
        last = max((i for i, b in enumerate(off_bytes) if b), default=-1)
        for i in range(last + 1):
            opcode |= 1 << i
            fields.append(off_bytes[i])
        if chunk != 0x10000:
            size_bytes = chunk.to_bytes(3, "little")
            last_s = max(i for i, b in enumerate(size_bytes) if b)
            for i in range(last_s + 1):
                opcode |= 1 << (4 + i)
                fields.append(size_bytes[i])
        out.append(opcode)
        out += fields
        offset += chunk
        size -= chunk


def _emit_insert(out: bytearray, literals: bytes) -> None:
    pos = 0
    while pos < len(literals):
        chunk = literals[pos : pos + 127]
        out.append(len(chunk))
        out += chunk
        pos += len(chunk)


_MAX_BUCKET_CANDIDATES = 64


def create_delta(base: bytes, target: bytes) -> bytes:
    """Build a Git-style delta transforming ``base`` into ``target``.

    Matches are found through a 4-byte-sequence index over ``base``;
    the longest match at each target position (>= 4 bytes) becomes a
    copy instruction, everything else is emitted as insert literals.
    """
    out = bytearray()
    out += _encode_uvarint(len(base))
    out += _encode_uvarint(len(target))
    if not target:
        return bytes(out)
    base_len = len(base)
    index: dict[bytes, list[int]] = {}
    for i in range(max(0, base_len - 3)):
        bucket = index.setdefault(base[i : i + 4], [])
        if len(bucket) < _MAX_BUCKET_CANDIDATES:
            bucket.append(i)
    pos = 0
    anchor = 0
    n = len(target)
    while pos + 4 <= n:
        best_len = 0
        best_off = 0
        for cand in index.get(target[pos : pos + 4], ()):
            if base_len - cand <= best_len:
                break  # later candidates can only match shorter spans
            # Longest common prefix of base[cand:] and target[pos:] via
            # binary search on slice equality (C-speed memcmp), lo is a
            # known-good length because the candidate shares 4 bytes.
            lo = 4
            hi = min(n - pos, base_len - cand)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if base[cand : cand + mid] == target[pos : pos + mid]:
                    lo = mid
                else:
                    hi = mid - 1
            if lo > best_len:
                best_len, best_off = lo, cand
        if best_len >= 4:
            if pos > anchor:
                _emit_insert(out, target[anchor:pos])
            _emit_copy(out, best_off, best_len)
            pos += best_len
            anchor = pos
        else:
            pos += 1
    if anchor < n:
        _emit_insert(out, target[anchor:])
    return bytes(out)


def apply_delta(base: bytes, delta: bytes) -> bytes:
    """Apply ``delta`` to ``base``; ``ValueError`` on any malformed input."""
    base_size, pos = _decode_uvarint(delta, 0)
    target_size, pos = _decode_uvarint(delta, pos)
    if base_size != len(base):
        raise ValueError(
            f"delta base size {base_size} != actual base size {len(base)}"
        )
    out = bytearray()
    while len(out) < target_size:
        if pos >= len(delta):
            raise ValueError("truncated delta: target incomplete")
        opcode = delta[pos]
        pos += 1
        if opcode & 0x80:
            offset = 0
            size = 0
            for i in range(4):
                if opcode & (1 << i):
                    if pos >= len(delta):
                        raise ValueError("truncated copy offset")
                    offset |= delta[pos] << (8 * i)
                    pos += 1
            for i in range(3):
                if opcode & (1 << (4 + i)):
                    if pos >= len(delta):
                        raise ValueError("truncated copy size")
                    size |= delta[pos] << (8 * i)
                    pos += 1
            if size == 0:
                size = 0x10000
            if offset + size > len(base):
                raise ValueError("copy instruction reads past the base")
            if len(out) + size > target_size:
                raise ValueError("copy instruction exceeds target size")
            out += base[offset : offset + size]
        elif opcode:
            if pos + opcode > len(delta):
                raise ValueError("truncated insert literals")
            if len(out) + opcode > target_size:
                raise ValueError("insert exceeds target size")
            out += delta[pos : pos + opcode]
            pos += opcode
        else:
            raise ValueError("invalid delta opcode 0")
    if len(out) != target_size:
        raise ValueError("delta produced wrong target size")
    if pos != len(delta):
        raise ValueError("trailing bytes after delta instructions")
    return bytes(out)


def object_id(obj_type: int, data: bytes) -> bytes:
    """Git-style object id: ``sha1("<type> <len>\\x00" + data)`` (20 bytes)."""
    if obj_type not in _TYPE_NAMES:
        raise ValueError(f"unknown object type {obj_type}")
    header = f"{_TYPE_NAMES[obj_type]} {len(data)}\x00".encode()
    return hashlib.sha1(header + data).digest()


def write_pack(objects: Sequence[tuple[int, bytes]]) -> bytes:
    """Serialize ``(type, data)`` objects into a packfile with SHA-1 trailer."""
    objs = list(objects)
    out = bytearray(b"PACK")
    out += _PACK_HEADER.pack(2, len(objs))
    for obj_type, data in objs:
        if obj_type not in _TYPE_NAMES:
            raise ValueError(f"unknown object type {obj_type}")
        out.append(obj_type)
        out += _encode_uvarint(len(data))
        out += data
    out += hashlib.sha1(bytes(out)).digest()
    return bytes(out)


def _parse_pack(data: bytes) -> tuple[list[tuple[int, bytes]], list[int]]:
    if len(data) < 4 + _PACK_HEADER.size + 20:
        raise ValueError("truncated packfile")
    if data[:4] != b"PACK":
        raise ValueError("bad packfile magic")
    version, count = _PACK_HEADER.unpack(data[4 : 4 + _PACK_HEADER.size])
    if version != 2:
        raise ValueError(f"unsupported pack version {version}")
    if hashlib.sha1(data[:-20]).digest() != data[-20:]:
        raise ValueError("packfile checksum mismatch")
    pos = 4 + _PACK_HEADER.size
    end = len(data) - 20
    objects: list[tuple[int, bytes]] = []
    offsets: list[int] = []
    for _ in range(count):
        if pos >= end:
            raise ValueError("truncated packfile entry")
        offsets.append(pos)
        obj_type = data[pos]
        pos += 1
        if obj_type not in _TYPE_NAMES:
            raise ValueError(f"unknown object type {obj_type}")
        size, pos = _decode_uvarint(data, pos, end)
        if pos + size > end:
            raise ValueError("truncated packfile object data")
        objects.append((obj_type, bytes(data[pos : pos + size])))
        pos += size
    if pos != end:
        raise ValueError("packfile has trailing bytes before checksum")
    return objects, offsets


def read_pack(data: bytes) -> list[tuple[int, bytes]]:
    """Parse a packfile, verifying magic, version, and trailer checksum."""
    objects, _ = _parse_pack(data)
    return objects


def object_offsets(pack: bytes) -> list[int]:
    """Byte offset of each object entry inside ``pack``, in pack order."""
    _, offsets = _parse_pack(pack)
    return offsets


def build_pack_index(pack: bytes) -> bytes:
    """Build the fanout index (see README section 2.2) for ``pack``."""
    objects, offsets = _parse_pack(pack)
    entries = sorted(
        (object_id(t, d), off) for (t, d), off in zip(objects, offsets)
    )
    fanout = [0] * 256
    for oid, _ in entries:
        fanout[oid[0]] += 1
    running = 0
    for i in range(256):
        running += fanout[i]
        fanout[i] = running
    out = bytearray()
    for value in fanout:
        out += struct.pack(">I", value)
    for oid, off in entries:
        out += oid
        out += struct.pack(">I", off)
    out += pack[-20:]
    out += hashlib.sha1(bytes(out)).digest()
    return bytes(out)


def lookup_pack_index(index: bytes, oid: bytes) -> int | None:
    """Return the pack offset for ``oid`` via the fanout, or ``None``."""
    if len(oid) != 20:
        raise ValueError(f"object id must be 20 bytes, got {len(oid)}")
    fanout_end = 256 * 4
    if len(index) < fanout_end + 40:
        raise ValueError("truncated pack index")
    if hashlib.sha1(index[:-20]).digest() != index[-20:]:
        raise ValueError("pack index checksum mismatch")
    fanout = struct.unpack(">256I", index[:fanout_end])
    prev = 0
    for value in fanout:
        if value < prev:
            raise ValueError("non-monotonic pack index fanout")
        prev = value
    total = fanout[255]
    if len(index) != fanout_end + total * 24 + 40:
        raise ValueError("pack index size does not match fanout count")
    lo_count = fanout[oid[0] - 1] if oid[0] > 0 else 0
    hi_count = fanout[oid[0]]
    lo, hi = lo_count, hi_count
    base = fanout_end
    while lo < hi:
        mid = (lo + hi) // 2
        entry_oid = index[base + mid * 24 : base + mid * 24 + 20]
        if entry_oid < oid:
            lo = mid + 1
        else:
            hi = mid
    if lo < hi_count:
        entry_oid = index[base + lo * 24 : base + lo * 24 + 20]
        if entry_oid == oid:
            return struct.unpack(
                ">I", index[base + lo * 24 + 20 : base + lo * 24 + 24]
            )[0]
    return None


def _diff_edits(base: list[str], side: list[str]) -> list[tuple[int, int, list[str]]]:
    """Coalesced ``(start, end, replacement)`` edits from ``base`` to ``side``."""
    n, m = len(base), len(side)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            if base[i] == side[j]:
                dp[i][j] = dp[i + 1][j + 1] + 1
            else:
                dp[i][j] = max(dp[i + 1][j], dp[i][j + 1])
    edits: list[tuple[int, int, list[str]]] = []
    i = j = 0
    while i < n or j < m:
        if i < n and j < m and base[i] == side[j]:
            i += 1
            j += 1
            continue
        start = i
        replacement: list[str] = []
        while (i < n or j < m) and not (
            i < n and j < m and base[i] == side[j]
        ):
            if j >= m or (i < n and dp[i + 1][j] >= dp[i][j + 1]):
                i += 1  # delete base[i]
            else:
                replacement.append(side[j])
                j += 1
        edits.append((start, i, replacement))
    return edits


def _apply_span(
    base: list[str], cs: int, ce: int, edits: list[tuple[int, int, list[str]]]
) -> list[str]:
    out: list[str] = []
    cur = cs
    for start, end, replacement in edits:
        out += base[cur:start]
        out += replacement
        cur = end
    out += base[cur:ce]
    return out


def merge_lines(
    base: Sequence[str],
    ours: Sequence[str],
    theirs: Sequence[str],
    labels: tuple[str, str] = ("ours", "theirs"),
) -> MergeResult:
    """Three-way line merge of ``ours``/``theirs`` against common ``base``."""
    if len(labels) != 2:
        raise ValueError("labels must be a (ours, theirs) pair")
    base = list(base)
    ours_edits = _diff_edits(base, list(ours))
    theirs_edits = _diff_edits(base, list(theirs))
    out: list[str] = []
    conflicts = 0
    pos = 0
    io = it = 0

    def joinable(edit, cs: int, ce: int) -> bool:
        return edit[0] < ce or (edit[0] == ce and cs == ce)

    while io < len(ours_edits) or it < len(theirs_edits):
        # Seed the cluster with the earliest pending edit (ours wins ties).
        take_ours = it >= len(theirs_edits) or (
            io < len(ours_edits)
            and ours_edits[io][0] <= theirs_edits[it][0]
        )
        if take_ours:
            seed = ours_edits[io]
            io += 1
            cluster_ours = [seed]
            cluster_theirs = []
        else:
            seed = theirs_edits[it]
            it += 1
            cluster_theirs = [seed]
            cluster_ours = []
        cs, ce = seed[0], seed[1]
        growing = True
        while growing:
            growing = False
            if io < len(ours_edits) and joinable(ours_edits[io], cs, ce):
                cluster_ours.append(ours_edits[io])
                ce = max(ce, ours_edits[io][1])
                io += 1
                growing = True
            if it < len(theirs_edits) and joinable(theirs_edits[it], cs, ce):
                cluster_theirs.append(theirs_edits[it])
                ce = max(ce, theirs_edits[it][1])
                it += 1
                growing = True
        out += base[pos:cs]
        if cluster_ours and cluster_theirs:
            ours_slice = _apply_span(base, cs, ce, cluster_ours)
            theirs_slice = _apply_span(base, cs, ce, cluster_theirs)
            if ours_slice == theirs_slice:
                out += ours_slice
            else:
                conflicts += 1
                out.append(f"<<<<<<< {labels[0]}")
                out += ours_slice
                out.append("=======")
                out += theirs_slice
                out.append(f">>>>>>> {labels[1]}")
        elif cluster_ours:
            out += _apply_span(base, cs, ce, cluster_ours)
        else:
            out += _apply_span(base, cs, ce, cluster_theirs)
        pos = ce
    out += base[pos:]
    return MergeResult(lines=out, conflicts=conflicts)


def merge_text(
    base: str,
    ours: str,
    theirs: str,
    labels: tuple[str, str] = ("ours", "theirs"),
) -> tuple[str, int]:
    """Text wrapper over :func:`merge_lines`; returns ``(text, conflicts)``."""
    result = merge_lines(
        base.splitlines(), ours.splitlines(), theirs.splitlines(), labels
    )
    text = "\n".join(result.lines)
    if result.lines:
        text += "\n"
    return text, result.conflicts
