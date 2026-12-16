# Lesson 19-05: Developer Experience: Actionable Errors, CLI & API Diagnostics

**Track:** `19-ux-hci` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 60 min
**Prerequisite:** 00-03

> Reference: self-contained DX linter for CLI and HTTP API diagnostics and
> surface contracts. Define all dataclasses and catalogs in Python stdlib.

---

## 1. Why This Matters

Developer Experience (DX) is Human-Computer Interaction where the user is an
engineer under deadline pressure. When a CLI exits with status `0` after failing,
returns `"ERR_402"` with no context, dumps a raw Python traceback instead of
identifying `--port`, or mixes `snake_case` and `camelCase` flags across sibling
subcommands, the interface forces trial-and-error debugging.

Good diagnostics treat errors as a structured recovery conversation: state **what
failed**, explain **why** it happened, pinpoint the **offending field or flag**,
tell the caller **how to fix it**, and pair the text with honest POSIX exit
codes or HTTP status semantics. Paired with the **Principle of Least
Astonishment** on operation names, defaults, and idempotency, a DX linter
catches hostile APIs before they reach users.

---

## 2. Core Mental Model

### 2.1 Anatomy of an Actionable Diagnostic

```text
  ErrorDiagnostic (CLI or HTTP API)
     |
     +--> [1] Anti-patterns? ------> empty / bare-error-code / raw-stack-trace
     +--> [2] Structure? ----------> what_failed + why + how_to_fix + field_locator
     +--> [3] Machine semantics? --> POSIX exit_code (CLI) / HTTP status (HTTP_API)
     |
     v
  LintReport(score, violations, suggested_rewrite, passed)
```

Every `ErrorDiagnostic` is scored on four content checks and its transport
semantics:

1. **What failed:** Concrete summary of the failed operation (not empty, not a
   bare code like `"ERR_500"` or `"404"`, not a raw stack trace, and not a generic
   placeholder such as `"Error"` or `"Unknown error"`).
2. **Why:** Causal explanation or constraint (`because`, `must be`, `expected`,
   `exceeds`, `not found`, `invalid`, etc., or explicit `why` field).
3. **How to fix:** Actionable remediation (`try`, `use`, `set`, `pass`, `run`,
   `specify`, `check`, etc., or explicit `how_to_fix` field).
4. **Field locator** (required for `category in {"invalid_input", "usage_error"}`):
   explicit `field_locator` or inline locator token (`--flag`, `` `field` ``,
   `$.json.path`, `line N`, `field '...'`).

### 2.2 Standard Exit Codes, HTTP Statuses & Least Astonishment

| Category | Canonical CLI Exit | Valid CLI Exits | Canonical HTTP | Valid HTTP |
| --- | --- | --- | --- | --- |
| `success` | `0` | `{0}` | `200` | `{200, 201, 204}` |
| `usage_error` | `2` | `{2, 64}` | `400` | `{400, 422}` |
| `invalid_input` | `2` | `{2, 65}` | `400` | `{400, 422}` |
| `unauthorized` | `77` | `{77, 1}` | `401` | `{401}` |
| `forbidden` | `77` | `{77, 1}` | `403` | `{403}` |
| `not_found` | `66` | `{66, 1}` | `404` | `{404}` |
| `conflict` | `1` | `{1}` | `409` | `{409}` |
| `rate_limited` | `1` | `{1, 75}` | `429` | `{429}` |
| `internal_error` | `1` | `{1, 70}` | `500` | `{500}` |
| `unavailable` | `69` | `{69, 75, 1}` | `503` | `{503}` |

Non-success CLI diagnostics returning `0` emit `"zero-exit-on-error"`; non-success
HTTP diagnostics returning `2xx` emit `"misleading-http-status"`. Other mismatches
against valid sets emit `"nonstandard-exit-code"` or `"nonstandard-http-status"`.

`lint_interface(operations)` enforces least astonishment across `OperationSpec`
catalogs:
- **Naming consistency:** Mixing multi-word styles (`snake_case`, `kebab-case`,
  `camelCase`) across operation names emits `"inconsistent-operation-naming"`;
  mixing styles across parameter names emits `"inconsistent-param-naming"`.
- **Read side-effects:** `GET`, `HEAD`, or `READ` with `has_side_effects=True`
  emits `"side-effect-in-read:<op>"`.
- **Idempotency semantics:** `GET`, `HEAD`, `PUT`, `DELETE`, or `READ` marked
  `idempotent=False` emits `"non-idempotent-semantics:<op>"`.
- **Predictable defaults:** Each entry in `unsafe_defaults` emits
  `"surprising-default:<op>:<param>"`.

### 2.3 Failure Modes & Edge Cases

- **Unknown categories:** `ErrorDiagnostic` validates `category` against
  `CANONICAL_EXIT_CODES`; unknown categories raise `ValueError`.
- **Structured vs. free-text diagnostics:** A caller may populate structured
  fields (`what_failed`, `why`, `how_to_fix`, `field_locator`) or embed them in
  `message`; the linter accepts either while still rejecting raw stack traces
  and bare codes in `message`. Even if a raw stack trace happens to contain a
  word such as `"invalid"`, the anti-pattern check prevents it from passing
  the `"what"` or `"why"` pillars.
- **Locator inference & rewrite guarantee:** When `field_locator` is omitted,
  `suggest_rewrite` and `rewrite_diagnostic` first scan `message` for an inline
  locator token (`--flag`, `$.path`, `` `name` ``, or `line N`), falling back
  to `--input` (CLI) or `$.payload` (HTTP API). `rewrite_diagnostic(diag)` must
  always produce a structured `ErrorDiagnostic` with canonical exit code or
  HTTP status whose `LintReport` passes (`passed=True`, `score=100`).
- **Single-word identifiers in naming checks:** In `lint_interface`, single
  lowercase identifiers such as `"id"` or `"list"` are style-neutral and must
  not trigger false inconsistency findings alongside `snake_case`, `kebab-case`,
  or `camelCase` identifiers.
- **Corpus metrics edge cases:** In `evaluate_corpus(samples)`, `samples` labels
  `True` mean "good diagnostic" (`lint_diagnostic(d).passed == True`). Handle
  empty sample lists (`accuracy=1.0`, `precision=1.0`, `recall=1.0`) and
  zero-denominator precision/recall safely (`0.0`).

### 2.4 Exact Starter API

- `DiagnosticKind` (`CLI = "cli"`, `HTTP_API = "http_api"`)
- `CANONICAL_EXIT_CODES`, `VALID_EXIT_CODES`, `CANONICAL_HTTP_STATUSES`, `VALID_HTTP_STATUSES`, `GOLD_CORPUS`
- `ErrorDiagnostic(code, kind, message, what_failed=None, why=None, how_to_fix=None, field_locator=None, exit_code=None, http_status=None, category="invalid_input")`
- `OperationSpec(name, kind, method="GET", idempotent=True, has_side_effects=False, params=(), unsafe_defaults=())`
- `LintReport(code, score, violations, suggested_rewrite, passed)`
- `InterfaceAuditReport(violations, score, passed)`
- `CatalogReport(diagnostic_reports, interface_report, average_score, passed)`
- `CorpusMetrics(total, accuracy, precision, recall, false_positives, false_negatives)`
- `lint_diagnostic(diag: ErrorDiagnostic) -> LintReport`
- `suggest_rewrite(diag: ErrorDiagnostic) -> str`
- `rewrite_diagnostic(diag: ErrorDiagnostic) -> ErrorDiagnostic`
- `lint_interface(operations: list[OperationSpec]) -> InterfaceAuditReport`
- `lint_catalog(diagnostics: list[ErrorDiagnostic], operations: list[OperationSpec]) -> CatalogReport`
- `evaluate_corpus(samples: list[tuple[ErrorDiagnostic, bool]] | tuple[tuple[ErrorDiagnostic, bool], ...]) -> CorpusMetrics`

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 19-05
```

Open `work/19-05/dx_linter.py` and implement the diagnostic linter, rewrite
synthesizer, least-astonishment interface checker, and corpus evaluator per §2.
Run:

```bash
./learn test 19-05
./learn test 19-05 --solution
```

---

## 4. Further Reading

- clig.dev, *Command Line Interface Guidelines* — Errors, Exit Codes, and Subcommand Naming.
- RFC 9457, *Problem Details for HTTP APIs* — machine-readable and human-actionable HTTP errors.
- Rust Compiler Error Index & Elm Compiler Diagnostics — gold standards for `what / why / how-to-fix` diagnostics.
- Geoffrey James, *The Tao of Programming* / Mike Cowlishaw, "Principle of Least Astonishment."
