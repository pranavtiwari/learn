"""Lesson 02-01 Reference Solution: Mini-Git Object Store."""

from __future__ import annotations

import hashlib
import zlib
from pathlib import Path


def init_repo(repo_path: Path) -> None:
    git_dir = repo_path / ".git"
    (git_dir / "objects").mkdir(parents=True, exist_ok=True)
    (git_dir / "refs" / "heads").mkdir(parents=True, exist_ok=True)
    (git_dir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")


def hash_object(
    repo_path: Path,
    data: bytes,
    obj_type: str = "blob",
    write: bool = True,
) -> str:
    header = f"{obj_type} {len(data)}".encode("utf-8") + b"\x00"
    store = header + data
    sha1_hex = hashlib.sha1(store).hexdigest()

    if write:
        obj_dir = repo_path / ".git" / "objects" / sha1_hex[:2]
        obj_file = obj_dir / sha1_hex[2:]
        if not obj_file.exists():
            obj_dir.mkdir(parents=True, exist_ok=True)
            obj_file.write_bytes(zlib.compress(store))

    return sha1_hex


def cat_file(repo_path: Path, sha1_hex: str) -> tuple[str, bytes]:
    obj_file = repo_path / ".git" / "objects" / sha1_hex[:2] / sha1_hex[2:]
    if not obj_file.exists():
        raise FileNotFoundError(f"Git object not found: {sha1_hex}")

    raw = zlib.decompress(obj_file.read_bytes())
    header, sep, payload = raw.partition(b"\x00")
    if not sep:
        raise ValueError("Malformed Git object: missing NUL separator")

    obj_type, size_str = header.decode("utf-8").split(" ", 1)
    if int(size_str) != len(payload):
        raise ValueError(f"Corrupt Git object: expected {size_str} bytes, got {len(payload)}")

    return obj_type, payload


def write_tree(repo_path: Path, directory: Path | None = None) -> str:
    target = directory if directory is not None else repo_path
    entries: list[bytes] = []

    for item in sorted(target.iterdir(), key=lambda p: p.name):
        if item.name == ".git":
            continue
        if item.is_dir():
            mode = "40000"
            sha_hex = write_tree(repo_path, item)
        elif item.is_file():
            mode = "100644"
            sha_hex = hash_object(repo_path, item.read_bytes(), obj_type="blob", write=True)
        else:
            continue

        entry_bytes = f"{mode} {item.name}".encode("utf-8") + b"\x00" + bytes.fromhex(sha_hex)
        entries.append(entry_bytes)

    return hash_object(repo_path, b"".join(entries), obj_type="tree", write=True)


def commit_tree(
    repo_path: Path,
    tree_sha: str,
    message: str,
    parent_sha: str | None = None,
    author: str = "Learner <learner@example.com>",
    timestamp: int = 0,
) -> str:
    lines = [f"tree {tree_sha}"]
    if parent_sha:
        lines.append(f"parent {parent_sha}")
    lines.append(f"author {author} {timestamp} +0000")
    lines.append(f"committer {author} {timestamp} +0000")
    lines.append("")
    lines.append(message)
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    return hash_object(repo_path, payload, obj_type="commit", write=True)
