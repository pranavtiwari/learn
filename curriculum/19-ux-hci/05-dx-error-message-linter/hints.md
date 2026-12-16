# Hints for 19-05: Developer Experience: Actionable Errors, CLI & API Diagnostics

## Level 1 — Separate Anti-Pattern Detection from Structural Pillars

First check if `message` is empty, a bare code (e.g., `"ERR_402"` or `"500"`),
or a raw stack trace (`"Traceback (most recent call last):"`). Those three
anti-patterns short-circuit "what failed" / "why" / "how to fix" detection on raw
`message` text so a stack trace containing the word `"invalid"` does not
accidentally pass the `"why"` check.

## Level 2 — Checking Exit Codes, HTTP Statuses, and Naming Styles

Use `VALID_EXIT_CODES[diag.category]` for CLI diagnostics (checking
`exit_code == 0` on non-success first for `"zero-exit-on-error"`) and
`VALID_HTTP_STATUSES[diag.category]` for HTTP diagnostics (checking
`200 <= http_status < 300` on non-success first for `"misleading-http-status"`).
For `lint_interface`, classify multi-word identifiers with regexes (`_` →
`snake_case`, `-` → `kebab-case`, internal uppercase → `camelCase`) and ignore
single lowercase words like `"id"` or `"list"` so they do not trigger false
inconsistency warnings.

## Level 3 — Guaranteeing Rewrites Pass the Linter

```python
def rewrite_diagnostic(diag: ErrorDiagnostic) -> ErrorDiagnostic:
    locator = (diag.field_locator or "").strip() or (
        "--input" if diag.kind == DiagnosticKind.CLI else "$.payload"
    )
    what = (diag.what_failed or "").strip() or _default_what(diag, locator)
    why = (diag.why or "").strip() or _default_why(diag, locator)
    fix = (diag.how_to_fix or "").strip() or _default_fix(diag, locator)
    ...
```

Make sure the rewritten `message` combines `[code] what (field): why Fix: fix`
without stack-trace markers, and sets `exit_code` (CLI) or `http_status` (HTTP)
to the canonical table value for `diag.category`. That guarantees
`lint_diagnostic(rewrite_diagnostic(diag)).passed` is always `True`.
