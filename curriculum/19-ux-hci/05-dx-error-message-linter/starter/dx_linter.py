"""Lesson 19-05: DX error message & surface linter (starter).

Implement lint_diagnostic, suggest_rewrite, rewrite_diagnostic, lint_interface,
lint_catalog, and evaluate_corpus per README section 2. Dataclasses, enums,
standard code tables, and GOLD_CORPUS are provided.
"""

from __future__ import annotations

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


def lint_diagnostic(diag: ErrorDiagnostic) -> LintReport:
    raise NotImplementedError("TODO: implement lint_diagnostic")


def suggest_rewrite(diag: ErrorDiagnostic) -> str:
    raise NotImplementedError("TODO: implement suggest_rewrite")


def rewrite_diagnostic(diag: ErrorDiagnostic) -> ErrorDiagnostic:
    raise NotImplementedError("TODO: implement rewrite_diagnostic")


def lint_interface(operations: list[OperationSpec]) -> InterfaceAuditReport:
    raise NotImplementedError("TODO: implement lint_interface")


def lint_catalog(
    diagnostics: list[ErrorDiagnostic], operations: list[OperationSpec]
) -> CatalogReport:
    raise NotImplementedError("TODO: implement lint_catalog")


def evaluate_corpus(
    samples: list[tuple[ErrorDiagnostic, bool]] | tuple[tuple[ErrorDiagnostic, bool], ...],
) -> CorpusMetrics:
    raise NotImplementedError("TODO: implement evaluate_corpus")
