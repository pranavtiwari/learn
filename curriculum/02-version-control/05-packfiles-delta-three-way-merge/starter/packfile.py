"""Lesson 02-05: Git-inspired deltas, packfiles, fanout index, 3-way merge (starter)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

TYPE_COMMIT = 1
TYPE_TREE = 2
TYPE_BLOB = 3
TYPE_TAG = 4

_TYPE_NAMES = {1: "commit", 2: "tree", 3: "blob", 4: "tag"}


@dataclass
class MergeResult:
    """Result of a three-way line merge."""

    lines: list[str]
    conflicts: int = 0

    @property
    def clean(self) -> bool:
        """True when the merge produced no conflict hunks."""
        return self.conflicts == 0


def create_delta(base: bytes, target: bytes) -> bytes:
    """Build a Git-style delta transforming ``base`` into ``target``."""
    raise NotImplementedError("TODO: implement create_delta")


def apply_delta(base: bytes, delta: bytes) -> bytes:
    """Apply ``delta`` to ``base``; ``ValueError`` on any malformed input."""
    raise NotImplementedError("TODO: implement apply_delta")


def object_id(obj_type: int, data: bytes) -> bytes:
    """Git-style object id: ``sha1("<type> <len>\\x00" + data)`` (20 bytes)."""
    raise NotImplementedError("TODO: implement object_id")


def write_pack(objects: Sequence[tuple[int, bytes]]) -> bytes:
    """Serialize ``(type, data)`` objects into a packfile with SHA-1 trailer."""
    raise NotImplementedError("TODO: implement write_pack")


def read_pack(data: bytes) -> list[tuple[int, bytes]]:
    """Parse a packfile, verifying magic, version, and trailer checksum."""
    raise NotImplementedError("TODO: implement read_pack")


def object_offsets(pack: bytes) -> list[int]:
    """Byte offset of each object entry inside ``pack``, in pack order."""
    raise NotImplementedError("TODO: implement object_offsets")


def build_pack_index(pack: bytes) -> bytes:
    """Build the fanout index (see README section 2.2) for ``pack``."""
    raise NotImplementedError("TODO: implement build_pack_index")


def lookup_pack_index(index: bytes, oid: bytes) -> int | None:
    """Return the pack offset for ``oid`` via the fanout, or ``None``."""
    raise NotImplementedError("TODO: implement lookup_pack_index")


def merge_lines(
    base: Sequence[str],
    ours: Sequence[str],
    theirs: Sequence[str],
    labels: tuple[str, str] = ("ours", "theirs"),
) -> MergeResult:
    """Three-way line merge of ``ours``/``theirs`` against common ``base``."""
    raise NotImplementedError("TODO: implement merge_lines")


def merge_text(
    base: str,
    ours: str,
    theirs: str,
    labels: tuple[str, str] = ("ours", "theirs"),
) -> tuple[str, int]:
    """Text wrapper over :func:`merge_lines`; returns ``(text, conflicts)``."""
    raise NotImplementedError("TODO: implement merge_text")
