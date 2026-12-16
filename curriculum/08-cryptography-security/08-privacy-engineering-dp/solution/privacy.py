"""Lesson 08-08: Privacy Engineering -- PII redaction & differential privacy.

Pipeline: detect PII -> redact/tokenize -> aggregate (k-anonymity / l-diversity)
-> answer with epsilon-differential privacy (Laplace mechanism) under a
tracked privacy budget.  Stdlib only.
"""

from __future__ import annotations

import math
import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any


# ---------------------------------------------------------------------------
# PII detection
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PIIFinding:
    kind: str
    start: int
    end: int
    value: str


_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_CREDIT_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_PHONE_RE = re.compile(
    r"(?<![\d-])(?:\+1[- ])?(?:\(\d{3}\)[ ]?|\d{3}[- ]?)\d{3}[- ]?\d{4}(?![\d-])"
)


def luhn_valid(digits: str) -> bool:
    """Return True iff ``digits`` passes the Luhn checksum.

    Spaces and dashes are stripped first.  The remaining string must be
    13-19 digits (all digits), otherwise False.
    """
    cleaned = digits.replace(" ", "").replace("-", "")
    if not cleaned.isdigit() or not (13 <= len(cleaned) <= 19):
        return False
    total = 0
    # Double every second digit starting with the one left of the check digit.
    for i, ch in enumerate(reversed(cleaned)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def find_pii(text: str) -> list[PIIFinding]:
    """Find non-overlapping PII spans in ``text``, sorted by start.

    Candidates are collected from every pattern, sorted by
    ``(start, -(length))`` (earliest first; longest wins ties at the same
    start), and accepted greedily if they do not overlap an already
    accepted finding.  Credit-card candidates must additionally pass Luhn.
    """
    candidates: list[PIIFinding] = []

    for m in _EMAIL_RE.finditer(text):
        candidates.append(PIIFinding("email", m.start(), m.end(), m.group()))
    for m in _SSN_RE.finditer(text):
        candidates.append(PIIFinding("ssn", m.start(), m.end(), m.group()))
    for m in _CREDIT_RE.finditer(text):
        value = m.group()
        end = m.end()
        # The pattern's trailing separator class may swallow one following
        # space/dash; trim it so the span covers exactly the card number.
        while value and value[-1] in (" ", "-"):
            value = value[:-1]
            end -= 1
        normalized = re.sub(r"\D", "", value)
        if 13 <= len(normalized) <= 19 and luhn_valid(normalized):
            candidates.append(PIIFinding("credit_card", m.start(), end, value))
    for m in _PHONE_RE.finditer(text):
        candidates.append(PIIFinding("phone", m.start(), m.end(), m.group()))

    candidates.sort(key=lambda f: (f.start, -(f.end - f.start)))
    accepted: list[PIIFinding] = []
    for cand in candidates:
        if any(cand.start < a.end and a.start < cand.end for a in accepted):
            continue
        accepted.append(cand)
    accepted.sort(key=lambda f: f.start)
    return accepted


# ---------------------------------------------------------------------------
# Redaction
# ---------------------------------------------------------------------------

class Redactor:
    """Stateful redactor: tokenize mode keeps consistent pseudonyms."""

    def __init__(self, replacement: str = "[REDACTED]") -> None:
        self._replacement = replacement
        self._tokens: dict[tuple[str, str], str] = {}
        self._counters: dict[str, int] = {}

    def _token_for(self, kind: str, value: str) -> str:
        key = (kind, value)
        token = self._tokens.get(key)
        if token is None:
            n = self._counters.get(kind, 0) + 1
            self._counters[kind] = n
            token = f"[{kind}_{n}]"
            self._tokens[key] = token
        return token

    def redact_text(self, text: str, mode: str = "replace") -> str:
        if mode not in ("replace", "tokenize"):
            raise ValueError(f"invalid mode: {mode!r}")
        findings = find_pii(text)
        if mode == "replace":
            replacements = [self._replacement] * len(findings)
        else:
            # Assign tokens left-to-right (first-appearance order).
            replacements = [self._token_for(f.kind, f.value) for f in findings]
        result = text
        for finding, repl in zip(reversed(findings), reversed(replacements)):
            result = result[: finding.start] + repl + result[finding.end :]
        return result

    def redact_obj(self, obj: Any) -> Any:
        """Deep transformed copy in tokenize mode; input is not mutated."""
        if isinstance(obj, str):
            return self.redact_text(obj, mode="tokenize")
        if isinstance(obj, dict):
            out: dict[Any, Any] = {}
            for k, v in obj.items():
                new_key = (
                    self.redact_text(k, mode="tokenize")
                    if isinstance(k, str)
                    else k
                )
                out[new_key] = self.redact_obj(v)
            return out
        if isinstance(obj, list):
            return [self.redact_obj(v) for v in obj]
        if isinstance(obj, tuple):
            return tuple(self.redact_obj(v) for v in obj)
        if isinstance(obj, set):
            return {self.redact_obj(v) for v in obj}
        return obj


def redact_text(text: str, mode: str = "replace") -> str:
    """Convenience: redact with a fresh Redactor (counters reset per call)."""
    return Redactor().redact_text(text, mode=mode)


# ---------------------------------------------------------------------------
# k-anonymity / l-diversity
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class KResult:
    is_k_anonymous: bool
    min_group_size: int
    violating_groups: tuple[tuple[Any, ...], ...]


def _sorted_keys(keys: Any) -> tuple[tuple[Any, ...], ...]:
    items = list(keys)
    try:
        items.sort()
    except TypeError:
        items.sort(key=repr)
    return tuple(items)


def _group_records(
    records: Sequence[Mapping[str, Any]],
    quasi_identifiers: Sequence[str],
) -> dict[tuple[Any, ...], list[Mapping[str, Any]]]:
    groups: dict[tuple[Any, ...], list[Mapping[str, Any]]] = {}
    for rec in records:
        key = tuple(rec.get(q) for q in quasi_identifiers)
        groups.setdefault(key, []).append(rec)
    return groups


def check_k_anonymity(
    records: Sequence[Mapping[str, Any]],
    quasi_identifiers: Sequence[str],
    k: int,
) -> KResult:
    """Check k-anonymity over ``quasi_identifiers``.

    Empty input is vacuously k-anonymous: ``KResult(True, 0, ())``.
    """
    if k < 1:
        raise ValueError("k must be >= 1")
    if not records:
        return KResult(True, 0, ())
    groups = _group_records(records, quasi_identifiers)
    sizes = {key: len(members) for key, members in groups.items()}
    violating = _sorted_keys(key for key, size in sizes.items() if size < k)
    return KResult(len(violating) == 0, min(sizes.values()), violating)


def suppress_to_k(
    records: Sequence[Mapping[str, Any]],
    quasi_identifiers: Sequence[str],
    k: int,
) -> list[dict[str, Any]]:
    """Return records (same dict objects, order preserved) in groups >= k."""
    if k < 1:
        raise ValueError("k must be >= 1")
    groups = _group_records(records, quasi_identifiers)
    kept_keys = {key for key, members in groups.items() if len(members) >= k}
    return [
        rec  # type: ignore[list-item]
        for rec in records
        if tuple(rec.get(q) for q in quasi_identifiers) in kept_keys
    ]


def check_l_diversity(
    records: Sequence[Mapping[str, Any]],
    quasi_identifiers: Sequence[str],
    sensitive: str,
    l: int,
) -> list[tuple[Any, ...]]:
    """Sorted quasi-identifier groups with < ``l`` distinct sensitive values."""
    if l < 1:
        raise ValueError("l must be >= 1")
    groups = _group_records(records, quasi_identifiers)
    violating = [
        key
        for key, members in groups.items()
        if len({rec.get(sensitive) for rec in members}) < l
    ]
    return list(_sorted_keys(violating))


# ---------------------------------------------------------------------------
# Differential privacy
# ---------------------------------------------------------------------------

class BudgetExhaustedError(Exception):
    """Raised when a query would exceed the total epsilon budget."""


def _validate_positive_finite(value: float, name: str) -> float:
    f = float(value)
    if not (math.isfinite(f) and f > 0.0):
        raise ValueError(f"{name} must be finite and > 0")
    return f


class PrivacyAccountant:
    """Tracks cumulative epsilon spend against a fixed total budget."""

    def __init__(self, epsilon_total: float) -> None:
        self._epsilon_total = _validate_positive_finite(epsilon_total, "epsilon_total")
        self._spent = 0.0

    @property
    def spent(self) -> float:
        return self._spent

    @property
    def remaining(self) -> float:
        return max(0.0, self._epsilon_total - self._spent)

    def spend(self, epsilon: float) -> None:
        eps = _validate_positive_finite(epsilon, "epsilon")
        if self._spent >= self._epsilon_total:
            raise BudgetExhaustedError(
                f"epsilon budget exhausted: spent={self._spent}, "
                f"requested={eps}, total={self._epsilon_total}"
            )
        new_spent = self._spent + eps
        if new_spent > self._epsilon_total and not math.isclose(
            new_spent, self._epsilon_total, rel_tol=1e-12, abs_tol=0.0
        ):
            raise BudgetExhaustedError(
                f"epsilon budget exhausted: spent={self._spent}, "
                f"requested={eps}, total={self._epsilon_total}"
            )
        self._spent = min(new_spent, self._epsilon_total)


def laplace_sample(scale: float, rng: random.Random) -> float:
    """Sample Laplace(0, ``scale``) by inverse CDF from ``rng``."""
    s = _validate_positive_finite(scale, "scale")
    u = rng.random() - 0.5
    if u == 0.0:
        return 0.0
    t = 2.0 * abs(u)
    if t >= 1.0:  # rng.random() returned exactly 0.0; avoid log(0)
        t = 1.0 - 1e-15
    sign = 1.0 if u > 0 else -1.0
    return -s * sign * math.log(1.0 - t)


class DPQueryEngine:
    """Bounded (replace-one) epsilon-DP query engine over in-memory records.

    Dataset size ``n`` is treated as fixed/public (bounded DP).  ``sum_query``
    and ``mean_query`` clamp every value to ``[lower, upper]`` before summing,
    and ``histogram`` calibrates noise to bounded L1 sensitivity ``2``
    (scale ``2.0 / epsilon``) while spending ``epsilon`` once (parallel
    composition over disjoint bins).  Validation and column lookups run before
    spending budget or drawing noise.
    """

    def __init__(
        self,
        records: Sequence[Mapping[str, float]],
        epsilon_total: float,
        seed: int = 0,
    ) -> None:
        self._records: list[Mapping[str, float]] = list(records)
        self.rng = random.Random(seed)
        self._accountant = PrivacyAccountant(epsilon_total)

    @property
    def accountant(self) -> PrivacyAccountant:
        return self._accountant

    def count(self, epsilon: float) -> float:
        eps = _validate_positive_finite(epsilon, "epsilon")
        scale = 1.0 / eps
        if not math.isfinite(scale):
            raise ValueError("1.0 / epsilon must be finite")
        self._accountant.spend(eps)
        return len(self._records) + laplace_sample(scale, self.rng)

    def _clamped_sum(self, column: str, lo: float, hi: float) -> float:
        total = 0.0
        for rec in self._records:
            val = float(rec[column])  # KeyError propagates before spending
            if not math.isfinite(val):
                raise ValueError(f"non-finite value in column {column!r}")
            total += min(max(val, lo), hi)
        return total

    def sum_query(
        self, column: str, lower: float, upper: float, epsilon: float
    ) -> float:
        lo, hi = float(lower), float(upper)
        if not (math.isfinite(lo) and math.isfinite(hi) and hi > lo):
            raise ValueError("lower and upper must be finite with upper > lower")
        eps = _validate_positive_finite(epsilon, "epsilon")
        sensitivity = hi - lo
        scale = sensitivity / eps
        if not (math.isfinite(sensitivity) and math.isfinite(scale)):
            raise ValueError("sensitivity / epsilon must be finite")
        true_value = self._clamped_sum(column, lo, hi)
        self._accountant.spend(eps)
        return true_value + laplace_sample(scale, self.rng)

    def mean_query(
        self, column: str, lower: float, upper: float, epsilon: float
    ) -> float:
        lo, hi = float(lower), float(upper)
        if not (math.isfinite(lo) and math.isfinite(hi) and hi > lo):
            raise ValueError("lower and upper must be finite with upper > lower")
        n = len(self._records)
        if n == 0:
            raise ValueError("mean_query on empty records")
        eps = _validate_positive_finite(epsilon, "epsilon")
        sensitivity = (hi - lo) / n
        scale = sensitivity / eps
        if not (math.isfinite(sensitivity) and math.isfinite(scale)):
            raise ValueError("sensitivity / epsilon must be finite")
        true_value = self._clamped_sum(column, lo, hi) / n
        self._accountant.spend(eps)
        return true_value + laplace_sample(scale, self.rng)

    def histogram(
        self,
        column: str,
        edges: Sequence[float],
        epsilon: float,
    ) -> list[float]:
        edges_list = [float(e) for e in edges]
        if len(edges_list) < 2:
            raise ValueError("edges must have at least 2 values")
        if not all(math.isfinite(e) for e in edges_list):
            raise ValueError("edges must be finite")
        if any(edges_list[i] >= edges_list[i + 1] for i in range(len(edges_list) - 1)):
            raise ValueError("edges must be strictly increasing")
        eps = _validate_positive_finite(epsilon, "epsilon")
        scale = 2.0 / eps
        if not math.isfinite(scale):
            raise ValueError("2.0 / epsilon must be finite")
        n_bins = len(edges_list) - 1
        counts = [0] * n_bins
        for rec in self._records:
            value = float(rec[column])  # KeyError propagates before spending
            if not math.isfinite(value):
                raise ValueError(f"non-finite value in column {column!r}")
            for i in range(n_bins):
                lo, hi = edges_list[i], edges_list[i + 1]
                is_last = i == n_bins - 1
                if (lo <= value < hi) or (is_last and value == hi):
                    counts[i] += 1
                    break
        # Bounded (replace-one) DP: replacing one record can move a count from
        # one bin to another, so L1 sensitivity is 2 (scale = 2.0 / epsilon).
        # Parallel composition: disjoint bins spend epsilon once.
        self._accountant.spend(eps)
        return [
            count + laplace_sample(scale, self.rng) for count in counts
        ]


__all__ = [
    "PIIFinding",
    "luhn_valid",
    "find_pii",
    "Redactor",
    "redact_text",
    "KResult",
    "check_k_anonymity",
    "suppress_to_k",
    "check_l_diversity",
    "BudgetExhaustedError",
    "PrivacyAccountant",
    "laplace_sample",
    "DPQueryEngine",
]
