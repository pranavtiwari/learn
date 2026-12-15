"""Lesson 02-03 Reference Solution: Code Review, CI & Release Engineering.

A local, deterministic model of a CI/release orchestrator:

- parse Conventional Commits and derive SemVer bumps / changelogs,
- simulate a speculative merge queue that batches pending commits,
  tests each batch once, and bisects a failing batch on failure,
- build reproducible artifact provenance manifests (SHA-256 digests).

All functions are pure and use only the Python standard library.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Callable, Iterable, Mapping


@dataclass(frozen=True)
class ConventionalCommit:
    """One parsed Conventional Commit.

    ``scope`` is ``None`` when the header has no ``(scope)`` part.
    ``body`` is ``""`` when the message has no body.
    """

    type: str
    scope: str | None
    breaking: bool
    description: str
    body: str = ""


@dataclass(frozen=True)
class MergeQueueResult:
    """Outcome of :func:`simulate_merge_queue`."""

    merged: tuple[str, ...]
    rejected: tuple[str, ...]
    batches_tested: int


_HEADER_RE = re.compile(r"^([a-z]+)(?:\(([^)]+)\))?(!)?:[ \t]*(.+)$")
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
_BREAKING_PREFIX = "BREAKING CHANGE:"


def parse_conventional_commit(message: str) -> ConventionalCommit:
    """Parse ``type[(scope)][!]: description`` plus optional body.

    The first line is the header. Everything after an optional blank
    line is the body (``""`` when absent). ``breaking`` is True when
    the header carries ``!`` before the colon or any body/footer line
    starts with ``BREAKING CHANGE:``.

    Raises ``ValueError`` for a missing/invalid type (must be
    ``[a-z]+``), a missing colon, an empty scope, or an empty
    description.
    """
    if not message:
        raise ValueError("empty commit message")
    lines = message.splitlines()
    if not lines:
        raise ValueError("empty commit message")
    match = _HEADER_RE.match(lines[0].strip())
    if match is None:
        raise ValueError(f"invalid conventional commit header: {lines[0]!r}")
    type_, raw_scope, bang, raw_description = match.groups()
    scope = raw_scope.strip() if raw_scope is not None else None
    if raw_scope is not None and not scope:
        raise ValueError("scope must be non-empty")
    description = raw_description.strip()
    if not description:
        raise ValueError("description must be non-empty")

    # Body: lines after the header, skipping one optional blank
    # separator line; stripped of surrounding whitespace/newlines.
    rest = lines[1:]
    if rest and rest[0] == "":
        rest = rest[1:]
    body = "\n".join(rest).strip()

    breaking = bool(bang) or any(
        line.startswith(_BREAKING_PREFIX) for line in lines[1:]
    )
    return ConventionalCommit(
        type=type_,
        scope=scope,
        breaking=breaking,
        description=description,
        body=body,
    )


def semver_bump(commits: Iterable[ConventionalCommit]) -> str:
    """Return ``"major"`` / ``"minor"`` / ``"patch"`` / ``"none"``.

    Any breaking commit -> major; else any ``feat`` -> minor; else
    any of ``fix``/``perf``/``revert`` -> patch; else none.
    """
    commits = list(commits)
    if any(c.breaking for c in commits):
        return "major"
    if any(c.type == "feat" for c in commits):
        return "minor"
    if any(c.type in ("fix", "perf", "revert") for c in commits):
        return "patch"
    return "none"


def parse_version(v: str) -> tuple[int, int, int]:
    """Parse a strict ``MAJOR.MINOR.PATCH`` version.

    Raises ``ValueError`` unless ``v`` matches ``^\\d+\\.\\d+\\.\\d+$``.
    """
    if not isinstance(v, str) or _VERSION_RE.match(v) is None:
        raise ValueError(f"invalid version: {v!r}")
    major, minor, patch = v.split(".")
    return int(major), int(minor), int(patch)


def next_version(current: str, bump: str) -> str:
    """Apply ``bump`` (major/minor/patch/none) to ``current``.

    Major/minor bumps reset all lower components to zero; ``none``
    returns ``current`` unchanged. Unknown bumps and invalid
    versions raise ``ValueError``.
    """
    major, minor, patch = parse_version(current)
    if bump == "none":
        return current
    if bump == "major":
        return f"{major + 1}.0.0"
    if bump == "minor":
        return f"{major}.{minor + 1}.0"
    if bump == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise ValueError(f"unknown bump: {bump!r}")


def _bullet(commit: ConventionalCommit) -> str:
    if commit.scope:
        return f"- **{commit.scope}:** {commit.description}"
    return f"- {commit.description}"


def generate_changelog(
    version: str,
    commits: Iterable[ConventionalCommit],
    date: str = "",
) -> str:
    """Render a Markdown changelog for ``version``.

    Header ``# {version}`` plus `` ({date})`` when ``date`` is given,
    then non-empty sections in the order Breaking Changes, Features,
    Fixes, Other Changes. Each entry is ``- {description}``, or
    ``- **{scope}:** {description}`` when the commit has a scope.
    The result ends with a trailing newline.
    """
    commits = list(commits)
    breaking = [c for c in commits if c.breaking]
    features = [c for c in commits if not c.breaking and c.type == "feat"]
    fixes = [
        c
        for c in commits
        if not c.breaking and c.type in ("fix", "perf")
    ]
    other = [
        c
        for c in commits
        if not c.breaking and c.type not in ("feat", "fix", "perf")
    ]
    sections = [
        ("Breaking Changes", breaking),
        ("Features", features),
        ("Fixes", fixes),
        ("Other Changes", other),
    ]
    header = f"# {version}" + (f" ({date})" if date else "")
    parts = [header]
    for title, entries in sections:
        if not entries:
            continue
        block_lines = [f"### {title}", ""] + [_bullet(c) for c in entries]
        parts.append("\n".join(block_lines))
    return "\n\n".join(parts) + "\n"


def simulate_merge_queue(
    pending: list[str],
    batch_passes: Callable[[tuple[str, ...]], bool],
    batch_size: int = 5,
) -> MergeQueueResult:
    """Simulate speculative batch testing of a merge queue.

    ``pending`` is processed in order in chunks of ``batch_size``.
    Each chunk is tested once via ``batch_passes``: a pass merges the
    whole chunk; a failure recursively splits the chunk in halves
    (left half tested first) until singletons, which merge or are
    rejected individually. ``batches_tested`` counts every call to
    ``batch_passes``. Raises ``ValueError`` if ``batch_size < 1``.
    """
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")
    merged: list[str] = []
    rejected: list[str] = []
    batches_tested = 0

    def process(chunk: tuple[str, ...]) -> None:
        nonlocal batches_tested
        batches_tested += 1
        if batch_passes(chunk):
            merged.extend(chunk)
            return
        if len(chunk) == 1:
            rejected.append(chunk[0])
            return
        mid = len(chunk) // 2
        process(chunk[:mid])
        process(chunk[mid:])

    for start in range(0, len(pending), batch_size):
        process(tuple(pending[start : start + batch_size]))
    return MergeQueueResult(
        merged=tuple(merged),
        rejected=tuple(rejected),
        batches_tested=batches_tested,
    )


def artifact_digest(data: bytes) -> str:
    """Return the SHA-256 hex digest of ``data``."""
    return hashlib.sha256(data).hexdigest()


def build_manifest(artifacts: Mapping[str, bytes]) -> dict[str, str]:
    """Return ``{name: digest}`` for every artifact, keys sorted."""
    return {name: artifact_digest(artifacts[name]) for name in sorted(artifacts)}


def verify_manifest(
    manifest: Mapping[str, str],
    artifacts: Mapping[str, bytes],
) -> bool:
    """Return True iff keys and digests match ``artifacts`` exactly."""
    if set(manifest.keys()) != set(artifacts.keys()):
        return False
    return all(
        manifest[name] == artifact_digest(data)
        for name, data in artifacts.items()
    )
