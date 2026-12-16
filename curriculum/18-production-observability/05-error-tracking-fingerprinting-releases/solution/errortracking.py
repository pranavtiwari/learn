"""Lesson 18-05: error fingerprinting, issue grouping, release health (starter)."""

from __future__ import annotations

import hashlib
import math
import os
import re
import statistics
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

_ADDR_RE = re.compile(r"0x[0-9a-fA-F]+")
_UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_NUM_RE = re.compile(r"\b\d{6,}\b")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _finite_ts(value: object, what: str = "timestamp") -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"{what} must be a finite number")
    return float(value)


@dataclass(frozen=True)
class Frame:
    function: str
    module: str = ""
    file: str = ""
    line: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.function, str) or not self.function.strip():
            raise ValueError("frame function must be non-empty")
        if isinstance(self.line, bool) or not isinstance(self.line, int) or self.line < 0:
            raise ValueError("frame line must be an int >= 0")


@dataclass(frozen=True)
class ErrorEvent:
    exception_type: str
    message: str
    frames: tuple[Frame, ...] = ()
    release: str = ""
    timestamp: float = 0.0
    user_id: str = ""
    session_id: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.exception_type, str) or not self.exception_type.strip():
            raise ValueError("exception_type must be non-empty")
        if not isinstance(self.message, str) or not self.message.strip():
            raise ValueError("message must be non-empty")
        _finite_ts(self.timestamp)


def normalize_message(message: str) -> str:
    """Replace volatile addresses/UUIDs/long numbers/emails with placeholders."""
    if not isinstance(message, str):
        raise ValueError("message must be a string")
    out = _ADDR_RE.sub("<addr>", message)
    out = _UUID_RE.sub("<uuid>", out)
    out = _EMAIL_RE.sub("<email>", out)
    out = _NUM_RE.sub("<num>", out)
    return out


def normalize_frame(frame: Frame) -> str:
    """'module.function@basename' — directories and line numbers dropped."""
    prefix = f"{frame.module}." if frame.module else ""
    base = os.path.basename(frame.file) if frame.file else ""
    return f"{prefix}{frame.function}@{base}"


def stack_fingerprint(frames: Sequence[Frame]) -> str:
    """Hash of the first 5 normalized frames (16 hex chars)."""
    joined = "\n".join(normalize_frame(f) for f in list(frames)[:5])
    return hashlib.sha256(joined.encode()).hexdigest()[:16]


def fingerprint(event: ErrorEvent) -> str:
    """Issue fingerprint: type + normalized message + top frames."""
    parts = [event.exception_type, normalize_message(event.message)]
    parts.extend(normalize_frame(f) for f in list(event.frames)[:5])
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]


@dataclass
class Issue:
    fingerprint: str
    exception_type: str
    title: str
    count: int = 0
    first_seen: float = 0.0
    last_seen: float = 0.0
    releases: set[str] = field(default_factory=set)
    users: set[str] = field(default_factory=set)
    resolved: bool = False
    regression: bool = False
    resolved_in_release: str | None = None


class IssueAggregator:
    """Groups events into issues; detects regressions after resolution."""

    def __init__(self) -> None:
        self._issues: dict[str, Issue] = {}

    def add(self, event: ErrorEvent) -> Issue:
        """Add an event, creating or updating its issue (regression-aware)."""
        fp = fingerprint(event)
        issue = self._issues.get(fp)
        ts = float(event.timestamp)
        if issue is None:
            issue = Issue(fingerprint=fp, exception_type=event.exception_type, title=normalize_message(event.message), count=0, first_seen=ts, last_seen=ts)
            self._issues[fp] = issue
        elif issue.resolved:
            issue.resolved = False
            issue.regression = True
            issue.resolved_in_release = None
        issue.count += 1
        issue.first_seen = min(issue.first_seen, ts)
        issue.last_seen = max(issue.last_seen, ts)
        if event.release:
            issue.releases.add(event.release)
        if event.user_id:
            issue.users.add(event.user_id)
        return issue

    def get(self, fp: str) -> Issue:
        """Issue by fingerprint; KeyError when absent."""
        return self._issues[fp]

    def resolve(self, fp: str, release: str | None = None) -> Issue:
        """Mark resolved (optionally in a release); KeyError when absent."""
        issue = self._issues[fp]
        issue.resolved = True
        issue.resolved_in_release = release
        return issue

    def issues(self) -> list[Issue]:
        """All issues sorted by (-count, fingerprint)."""
        return sorted(self._issues.values(), key=lambda i: (-i.count, i.fingerprint))


@dataclass(frozen=True)
class SessionRecord:
    release: str
    session_id: str
    user_id: str = ""
    crashed: bool = False
    timestamp: float = 0.0

    def __post_init__(self) -> None:
        if not isinstance(self.release, str) or not self.release:
            raise ValueError("release must be non-empty")
        if not isinstance(self.session_id, str) or not self.session_id:
            raise ValueError("session_id must be non-empty")
        _finite_ts(self.timestamp)


@dataclass(frozen=True)
class ReleaseHealth:
    release: str
    total_sessions: int
    crashed_sessions: int
    crash_free_rate: float
    total_users: int
    crash_free_users: int
    crash_free_user_rate: float


def release_health(sessions: Iterable[SessionRecord]) -> list[ReleaseHealth]:
    """Per-release crash-free session/user rates, sorted by release."""
    by_release: dict[str, dict[str, bool]] = {}
    user_crashed: dict[str, dict[str, bool]] = {}
    for rec in sessions:
        sess = by_release.setdefault(rec.release, {})
        sess[rec.session_id] = sess.get(rec.session_id, False) or bool(rec.crashed)
        if rec.user_id:
            users = user_crashed.setdefault(rec.release, {})
            users[rec.user_id] = users.get(rec.user_id, False) or bool(rec.crashed)
    out: list[ReleaseHealth] = []
    for release in sorted(by_release):
        sess = by_release[release]
        crashed = sum(1 for v in sess.values() if v)
        total = len(sess)
        users = user_crashed.get(release, {})
        free_users = sum(1 for v in users.values() if not v)
        out.append(ReleaseHealth(
            release=release, total_sessions=total, crashed_sessions=crashed,
            crash_free_rate=(1.0 - crashed / total) if total else 1.0,
            total_users=len(users), crash_free_users=free_users,
            crash_free_user_rate=(free_users / len(users)) if users else 1.0,
        ))
    return out


def is_spike(recent_count: int, baseline_counts: Sequence[int]) -> bool:
    """Spike iff recent >= 3*median(baseline) and recent-median >= 10."""
    def _check(n):
        if isinstance(n, bool) or not isinstance(n, int) or n < 0:
            raise ValueError("counts must be non-negative ints")
        return n
    recent = _check(recent_count)
    baseline = [_check(n) for n in baseline_counts]
    if not baseline:
        raise ValueError("baseline_counts must be non-empty")
    med = statistics.median(baseline)
    return recent >= 3 * med and (recent - med) >= 10


def detect_spike_buckets(counts: Mapping[str, int]) -> list[str]:
    """Buckets spiking vs the median of all other buckets, sorted."""
    spikes: list[str] = []
    for key in sorted(counts):
        others = [v for k, v in counts.items() if k != key]
        if others and is_spike(counts[key], others):
            spikes.append(key)
    return spikes
