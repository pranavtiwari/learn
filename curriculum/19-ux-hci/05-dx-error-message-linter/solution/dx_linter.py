"""Lesson 19-05: DX error message & surface linter (solution)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class DiagnosticKind(str, Enum):
    CLI = "cli"
    HTTP_API = "http_api"


CANONICAL_EXIT_CODES: dict[str, int] = {
    "success": 0,
    "usage_error": 2,
    "invalid_input": 2,
    "unauthorized": 77,
    "forbidden": 77,
    "not_found": 66,
    "conflict": 1,
    "rate_limited": 1,
    "internal_error": 1,
    "unavailable": 69,
}

VALID_EXIT_CODES: dict[str, frozenset[int]] = {
    "success": frozenset({0}),
    "usage_error": frozenset({2, 64}),
    "invalid_input": frozenset({2, 65}),
    "unauthorized": frozenset({77, 1}),
    "forbidden": frozenset({77, 1}),
    "not_found": frozenset({66, 1}),
    "conflict": frozenset({1}),
    "rate_limited": frozenset({1, 75}),
    "internal_error": frozenset({1, 70}),
    "unavailable": frozenset({69, 75, 1}),
}

CANONICAL_HTTP_STATUSES: dict[str, int] = {
    "success": 200,
    "usage_error": 400,
    "invalid_input": 400,
    "unauthorized": 401,
    "forbidden": 403,
    "not_found": 404,
    "conflict": 409,
    "rate_limited": 429,
    "internal_error": 500,
    "unavailable": 503,
}

VALID_HTTP_STATUSES: dict[str, frozenset[int]] = {
    "success": frozenset({200, 201, 204}),
    "usage_error": frozenset({400, 422}),
    "invalid_input": frozenset({400, 422}),
    "unauthorized": frozenset({401}),
    "forbidden": frozenset({403}),
    "not_found": frozenset({404}),
    "conflict": frozenset({409}),
    "rate_limited": frozenset({429}),
    "internal_error": frozenset({500}),
    "unavailable": frozenset({503}),
}

_BARE_CODE_RE = re.compile(
    r"^(?:err(?:or)?[\s_:-]*[a-z0-9_-]+|[A-Z][A-Z0-9_]{2,}|\d{3})$",
    re.IGNORECASE,
)
_STACK_TRACE_RE = re.compile(
    r"(?:traceback \(most recent call last\):|\n\s*file [\"']|nullpointerexception|\n\s*at [a-z0-9_.$]+\()",
    re.IGNORECASE,
)
_GENERIC_FAILURE_RE = re.compile(
    r"^(?:error|failed|failure|unknown error|something went wrong|invalid input|bad request)[.!?\s]*$",
    re.IGNORECASE,
)
_WHY_CUE_RE = re.compile(
    r"\b(?:because|due to|must be|expected|cannot|exceeds|not found|already exists|missing|expired|invalid|rejected|timed out|permission denied|is required|out of range|conflict|throttled|is not)\b",
    re.IGNORECASE,
)
_FIX_CUE_RE = re.compile(
    r"\b(?:try|use|set|pass|run|check|specify|provide|replace|remove|retry|ensure|add|update|see|did you mean|fix:|hint:|remediation:)\b",
    re.IGNORECASE,
)
_LOCATOR_RE = re.compile(
    r"(?:--[a-z0-9][a-z0-9_-]*|\$\.[a-z0-9_.\[\]]+|`[^`]+`|\bline\s+\d+|\b(?:field|flag|parameter|header)\s+['\"][^'\"]+['\"])",
    re.IGNORECASE,
)
_IDEMPOTENT_METHODS: frozenset[str] = frozenset({"GET", "HEAD", "PUT", "DELETE", "READ"})
_READ_METHODS: frozenset[str] = frozenset({"GET", "HEAD", "READ"})


@dataclass(frozen=True)
class ErrorDiagnostic:
    code: str
    kind: DiagnosticKind
    message: str
    what_failed: str | None = None
    why: str | None = None
    how_to_fix: str | None = None
    field_locator: str | None = None
    exit_code: int | None = None
    http_status: int | None = None
    category: str = "invalid_input"

    def __post_init__(self) -> None:
        if not isinstance(self.code, str) or not self.code.strip():
            raise ValueError("diagnostic code must be a non-empty string")
        if not isinstance(self.kind, DiagnosticKind):
            object.__setattr__(self, "kind", DiagnosticKind(self.kind))
        if self.category not in CANONICAL_EXIT_CODES:
            raise ValueError(f"unknown diagnostic category {self.category!r}")


@dataclass(frozen=True)
class OperationSpec:
    name: str
    kind: DiagnosticKind
    method: str = "GET"
    idempotent: bool = True
    has_side_effects: bool = False
    params: tuple[str, ...] = ()
    unsafe_defaults: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("operation name must be a non-empty string")
        if not isinstance(self.kind, DiagnosticKind):
            object.__setattr__(self, "kind", DiagnosticKind(self.kind))
        object.__setattr__(self, "params", tuple(self.params))
        object.__setattr__(self, "unsafe_defaults", tuple(self.unsafe_defaults))


@dataclass(frozen=True)
class LintReport:
    code: str
    score: int
    violations: tuple[str, ...]
    suggested_rewrite: str
    passed: bool


@dataclass(frozen=True)
class InterfaceAuditReport:
    violations: tuple[str, ...]
    score: int
    passed: bool


@dataclass(frozen=True)
class CatalogReport:
    diagnostic_reports: tuple[LintReport, ...]
    interface_report: InterfaceAuditReport
    average_score: float
    passed: bool


@dataclass(frozen=True)
class CorpusMetrics:
    total: int
    accuracy: float
    precision: float
    recall: float
    false_positives: int
    false_negatives: int


GOLD_CORPUS: tuple[tuple[ErrorDiagnostic, bool], ...] = (
    (
        ErrorDiagnostic(
            code="CLI_PORT_RANGE",
            kind=DiagnosticKind.CLI,
            message="Failed to bind server on --port 99999 because port must be between 1 and 65535. Pass --port 8080 or omit it to use the default.",
            field_locator="--port",
            exit_code=2,
            category="invalid_input",
        ),
        True,
    ),
    (
        ErrorDiagnostic(
            code="API_EMAIL_FORMAT",
            kind=DiagnosticKind.HTTP_API,
            message="Request validation failed at $.user.email because 'alice@' is missing a domain. Provide a valid email address like alice@example.com.",
            field_locator="$.user.email",
            http_status=400,
            category="invalid_input",
        ),
        True,
    ),
    (
        ErrorDiagnostic(
            code="API_RATE_LIMIT",
            kind=DiagnosticKind.HTTP_API,
            message="API request throttled because your token exceeded 100 requests/minute. Retry after 30s or use exponential backoff.",
            http_status=429,
            category="rate_limited",
        ),
        True,
    ),
    (
        ErrorDiagnostic(
            code="CLI_CONFIG_MISSING",
            kind=DiagnosticKind.CLI,
            message="Could not load config file at --config /etc/app.toml because the file does not exist. Run `app init` or pass --config with a valid path.",
            field_locator="--config",
            exit_code=66,
            category="not_found",
        ),
        True,
    ),
    (
        ErrorDiagnostic(
            code="API_AUTH_EXPIRED",
            kind=DiagnosticKind.HTTP_API,
            message="Authentication rejected because the bearer token expired at 12:00Z. Run `auth login` to obtain a fresh token.",
            http_status=401,
            category="unauthorized",
        ),
        True,
    ),
    (
        ErrorDiagnostic(
            code="CLI_FLAG_UNKNOWN",
            kind=DiagnosticKind.CLI,
            message="Unknown flag --verbos because it is not a supported option. Did you mean --verbose? Run `app --help` to list flags.",
            field_locator="--verbos",
            exit_code=2,
            category="usage_error",
        ),
        True,
    ),
    (
        ErrorDiagnostic(
            code="BAD_BARE_CODE",
            kind=DiagnosticKind.CLI,
            message="ERR_402",
            exit_code=1,
            category="invalid_input",
        ),
        False,
    ),
    (
        ErrorDiagnostic(
            code="BAD_TRACEBACK",
            kind=DiagnosticKind.HTTP_API,
            message="Traceback (most recent call last):\n  File \"server.py\", line 42, in handle\nKeyError: 'email'",
            http_status=500,
            category="internal_error",
        ),
        False,
    ),
    (
        ErrorDiagnostic(
            code="BAD_ZERO_EXIT",
            kind=DiagnosticKind.CLI,
            message="Could not parse --timeout because 'abc' is not an integer. Pass a positive number like --timeout 30.",
            field_locator="--timeout",
            exit_code=0,
            category="invalid_input",
        ),
        False,
    ),
    (
        ErrorDiagnostic(
            code="BAD_MISLEADING_HTTP",
            kind=DiagnosticKind.HTTP_API,
            message="User lookup failed because user_id was not found. Check the ID and try again.",
            http_status=200,
            category="not_found",
        ),
        False,
    ),
    (
        ErrorDiagnostic(
            code="BAD_NO_FIX",
            kind=DiagnosticKind.CLI,
            message="Invalid value for --workers because -3 is negative.",
            field_locator="--workers",
            exit_code=2,
            category="invalid_input",
        ),
        False,
    ),
    (
        ErrorDiagnostic(
            code="BAD_NO_LOCATOR",
            kind=DiagnosticKind.HTTP_API,
            message="Validation failed because the provided string is too short. Provide at least 8 characters.",
            http_status=400,
            category="invalid_input",
        ),
        False,
    ),
)


def _has_text(value: str | None) -> bool:
    return bool(value is not None and value.strip())


def _infer_locator(diag: ErrorDiagnostic) -> str:
    if _has_text(diag.field_locator):
        return diag.field_locator.strip()  # type: ignore[union-attr]
    m = _LOCATOR_RE.search(diag.message or "")
    if m:
        return m.group(0)
    return "--input" if diag.kind == DiagnosticKind.CLI else "$.payload"


def _default_what(diag: ErrorDiagnostic, locator: str) -> str:
    return f"Operation failed for {diag.code} at {locator}"


def _default_why(diag: ErrorDiagnostic, locator: str) -> str:
    defaults = {
        "usage_error": f"command syntax or flag {locator} was not recognized",
        "invalid_input": f"the value supplied for {locator} failed validation",
        "unauthorized": "authentication credentials are missing or expired",
        "forbidden": "caller lacks permission to access this resource",
        "not_found": "the requested resource or path could not be found",
        "conflict": "the operation conflicts with the current resource state",
        "rate_limited": "request rate exceeded the allowed quota",
        "internal_error": "an unexpected server-side fault occurred",
        "unavailable": "a required upstream dependency is temporarily unavailable",
        "success": "the operation completed",
    }
    return defaults[diag.category]


def _default_fix(diag: ErrorDiagnostic, locator: str) -> str:
    defaults = {
        "usage_error": "Run `--help` to inspect supported options and retry.",
        "invalid_input": f"Check the format of {locator} and provide a valid value.",
        "unauthorized": "Refresh your authentication token or API key and retry.",
        "forbidden": "Request the required role or scope from an administrator.",
        "not_found": "Verify the target identifier or file path exists and retry.",
        "conflict": "Fetch the latest resource version and reapply your change.",
        "rate_limited": "Wait for the rate-limit window to reset or retry with backoff.",
        "internal_error": "Retry the request; if it persists, report the request code.",
        "unavailable": "Retry after a short backoff once the dependency recovers.",
        "success": "No action needed.",
    }
    return defaults[diag.category]


def rewrite_diagnostic(diag: ErrorDiagnostic) -> ErrorDiagnostic:
    locator = _infer_locator(diag)
    what = (diag.what_failed or "").strip()
    if not what:
        raw = (diag.message or "").strip()
        if (
            raw
            and not _BARE_CODE_RE.match(raw)
            and not _STACK_TRACE_RE.search(raw)
            and not _GENERIC_FAILURE_RE.match(raw)
        ):
            what = raw.split(".")[0].strip()
        else:
            what = _default_what(diag, locator)
    why = (diag.why or "").strip() or _default_why(diag, locator)
    fix = (diag.how_to_fix or "").strip() or _default_fix(diag, locator)

    msg = f"[{diag.code}] {what} (at {locator}) because {why}. Fix: {fix}"
    if diag.kind == DiagnosticKind.CLI:
        exit_code = CANONICAL_EXIT_CODES[diag.category]
        http_status = None
    else:
        exit_code = None
        http_status = CANONICAL_HTTP_STATUSES[diag.category]

    return ErrorDiagnostic(
        code=diag.code,
        kind=diag.kind,
        message=msg,
        what_failed=what,
        why=why,
        how_to_fix=fix,
        field_locator=locator,
        exit_code=exit_code,
        http_status=http_status,
        category=diag.category,
    )


def suggest_rewrite(diag: ErrorDiagnostic) -> str:
    rewritten = rewrite_diagnostic(diag)
    if rewritten.kind == DiagnosticKind.CLI:
        return f"{rewritten.message} (exit_code={rewritten.exit_code})"
    return f"{rewritten.message} (http_status={rewritten.http_status})"


def lint_diagnostic(diag: ErrorDiagnostic) -> LintReport:
    msg = (diag.message or "").strip()
    violations: list[str] = []

    is_stack = bool(_STACK_TRACE_RE.search(msg))
    is_bare = bool(msg and _BARE_CODE_RE.match(msg))
    is_empty = not msg and not _has_text(diag.what_failed)

    if is_empty:
        violations.append("empty-message")
    if is_bare:
        violations.append("bare-error-code")
    if is_stack:
        violations.append("raw-stack-trace")

    usable_prose = bool(msg) and not is_bare and not is_stack

    has_what = _has_text(diag.what_failed) or (
        usable_prose and len(msg) >= 8 and not _GENERIC_FAILURE_RE.match(msg)
    )
    if not has_what:
        violations.append("missing-what-failed")

    has_why = _has_text(diag.why) or (usable_prose and bool(_WHY_CUE_RE.search(msg)))
    if not has_why:
        violations.append("missing-why")

    has_fix = _has_text(diag.how_to_fix) or (
        usable_prose and bool(_FIX_CUE_RE.search(msg))
    )
    if not has_fix:
        violations.append("missing-how-to-fix")

    if diag.category in {"invalid_input", "usage_error"}:
        has_locator = _has_text(diag.field_locator) or (
            usable_prose and bool(_LOCATOR_RE.search(msg))
        )
        if not has_locator:
            violations.append("missing-field-locator")

    if diag.kind == DiagnosticKind.CLI and diag.exit_code is not None:
        if diag.category != "success" and diag.exit_code == 0:
            violations.append("zero-exit-on-error")
        elif diag.exit_code not in VALID_EXIT_CODES[diag.category]:
            violations.append("nonstandard-exit-code")

    if diag.kind == DiagnosticKind.HTTP_API and diag.http_status is not None:
        if diag.category != "success" and 200 <= diag.http_status < 300:
            violations.append("misleading-http-status")
        elif diag.http_status not in VALID_HTTP_STATUSES[diag.category]:
            violations.append("nonstandard-http-status")

    tup = tuple(violations)
    score = max(0, 100 - 20 * len(tup))
    return LintReport(
        code=diag.code,
        score=score,
        violations=tup,
        suggested_rewrite=suggest_rewrite(diag),
        passed=not tup,
    )


def _detect_naming_style(identifier: str) -> str | None:
    s = identifier.strip().lstrip("-")
    if " " in s or "/" in s:
        s = s.split()[-1].strip("/").split("/")[-1]
    if "_" in s:
        return "snake_case"
    if "-" in s:
        return "kebab-case"
    if any(ch.isupper() for ch in s[1:]):
        return "camelCase"
    return None


def lint_interface(operations: list[OperationSpec]) -> InterfaceAuditReport:
    violations: list[str] = []
    op_styles: set[str] = set()
    param_styles: set[str] = set()

    for op in operations:
        style = _detect_naming_style(op.name)
        if style is not None:
            op_styles.add(style)
        for p in op.params:
            p_style = _detect_naming_style(p)
            if p_style is not None:
                param_styles.add(p_style)

        method = op.method.upper()
        if method in _READ_METHODS and op.has_side_effects:
            violations.append(f"side-effect-in-read:{op.name}")
        if method in _IDEMPOTENT_METHODS and not op.idempotent:
            violations.append(f"non-idempotent-semantics:{op.name}")
        for unsafe_param in op.unsafe_defaults:
            violations.append(f"surprising-default:{op.name}:{unsafe_param}")

    if len(op_styles) > 1:
        violations.append("inconsistent-operation-naming")
    if len(param_styles) > 1:
        violations.append("inconsistent-param-naming")

    tup = tuple(violations)
    score = max(0, 100 - 20 * len(tup))
    return InterfaceAuditReport(violations=tup, score=score, passed=not tup)


def lint_catalog(
    diagnostics: list[ErrorDiagnostic], operations: list[OperationSpec]
) -> CatalogReport:
    diag_reports = tuple(lint_diagnostic(d) for d in diagnostics)
    iface_report = lint_interface(operations)
    scores = [r.score for r in diag_reports] + ([iface_report.score] if operations else [])
    avg = sum(scores) / len(scores) if scores else 100.0
    passed = all(r.passed for r in diag_reports) and iface_report.passed
    return CatalogReport(
        diagnostic_reports=diag_reports,
        interface_report=iface_report,
        average_score=avg,
        passed=passed,
    )


def evaluate_corpus(
    samples: list[tuple[ErrorDiagnostic, bool]] | tuple[tuple[ErrorDiagnostic, bool], ...],
) -> CorpusMetrics:
    total = len(samples)
    if total == 0:
        return CorpusMetrics(
            total=0,
            accuracy=1.0,
            precision=1.0,
            recall=1.0,
            false_positives=0,
            false_negatives=0,
        )
    tp = fp = tn = fn = 0
    for diag, expected_good in samples:
        predicted_good = lint_diagnostic(diag).passed
        if predicted_good and expected_good:
            tp += 1
        elif predicted_good and not expected_good:
            fp += 1
        elif not predicted_good and not expected_good:
            tn += 1
        else:
            fn += 1

    accuracy = (tp + tn) / total
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    return CorpusMetrics(
        total=total,
        accuracy=accuracy,
        precision=precision,
        recall=recall,
        false_positives=fp,
        false_negatives=fn,
    )
