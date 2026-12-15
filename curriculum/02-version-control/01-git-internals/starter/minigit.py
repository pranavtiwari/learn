"""Lesson 02-01: Mini-Git Object Store from Scratch."""

from __future__ import annotations

from pathlib import Path


def init_repo(repo_path: Path) -> None:
    """Initialize a minimal .git directory structure."""
    raise NotImplementedError("TODO: implement init_repo")


def hash_object(
    repo_path: Path,
    data: bytes,
    obj_type: str = "blob",
    write: bool = True,
) -> str:
    """Hash `data` using Git's object format and optionally write it to .git/objects."""
    raise NotImplementedError("TODO: implement hash_object")


def cat_file(repo_path: Path, sha1_hex: str) -> tuple[str, bytes]:
    """Read an object from .git/objects and return (obj_type, payload_bytes)."""
    raise NotImplementedError("TODO: implement cat_file")


def write_tree(repo_path: Path, directory: Path | None = None) -> str:
    """Recursively write tree/blob objects for `directory` (default: repo_path), skipping .git."""
    raise NotImplementedError("TODO: implement write_tree")


def commit_tree(
    repo_path: Path,
    tree_sha: str,
    message: str,
    parent_sha: str | None = None,
    author: str = "Learner <learner@example.com>",
    timestamp: int = 0,
) -> str:
    """Create and store a Git commit object, returning its 40-char SHA-1 hex."""
    raise NotImplementedError("TODO: implement commit_tree")
