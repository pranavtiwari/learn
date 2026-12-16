# Lesson 10-05: Developer Tooling: Formatter, Linter & Incremental LSP Server

**Track:** `10-compilers` | **Difficulty:** L4 (Staff / Principal) | **Language:** Rust | **Est. Time:** 105 min

> Reference: Wadler, *A Prettier Printer* (1998); Lindig, *Strictly Pretty* (2000); Microsoft Language Server Protocol 3.17 Base & Text Document Specifications.

---

## 1. Why This Matters

Modern language toolchains spend far more CPU cycles serving editors than running batch builds. When a developer types a single character in an editor, three subsystems must respond in milliseconds without corrupting source text or crashing on half-written code:

1. **An error-recovering, span-preserving parser** turning incomplete UTF-8 buffers into a partial AST plus comment trivia.
2. **A Wadler-Lindig pretty-printer** laying out code inside a column budget without exponential backtracking while staying **idempotent** (`format(format(x, w), w) == format(x, w)`).
3. **An AST linter and incremental LSP server** emitting non-overlapping `TextEdit` autofixes, translating byte spans to LSP `(line, utf16_character)` positions, and serving diagnostics, hover, and go-to-definition over `Content-Length`-framed JSON-RPC.

---

## 2. Core Mental Model

### 2.1 Byte Spans, UTF-16 Coordinates, and Lossy Parsing

Every AST node (`Expr`, `Stmt`, `Param`, `Block`) carries a half-open UTF-8 byte `Span { start, end }`. LSP clients address text via 0-based `Position { line, character }` where `character` counts **UTF-16 code units** (BMP = 1 unit; supplementary characters like `😀` = 2 units across 4 UTF-8 bytes). `LineIndex` builds a `line_starts: Vec<usize>` table per revision and converts between byte offsets and LSP `Position`/`Range` without panicking on `\r\n` or multi-byte codepoints.

```text
Source buffer:  "let a = 1; // 😀\r\nlet b = 2;"
UTF-8 bytes:     0..14      14..18  18..20  20..30
UTF-16 cols:     0..14      14..16  (CRLF)  line 1, col 0..10
                            ^-- 1 emoji = 4 UTF-8 bytes = 2 UTF-16 units
```

`parse(src)` returns `Err(Vec<ParseError>)` if any lex or parse error occurs. `parse_lossy(src)` runs the same Pratt + recursive-descent parser with statement synchronization (`;` / `}` / keyword boundaries) and always returns `(Program, Vec<ParseError>)`, letting the LSP server publish syntax diagnostics while still serving hover and go-to-definition on valid statements. Line comments (`// ...`) are captured as `Comment { text, span }`.

### 2.2 Wadler-Lindig Layout & Idempotent Comment Attachment

Wadler's document algebra (`Doc`) separates structural grouping from line-breaking:

- `Text(s)` emits literal characters; `Nest(k, d)` adds `k` spaces to `d`'s indentation target.
- `Line` emits `" "` (`Flat`) or `\n` + indent (`Break`); `SoftLine` emits `""` (`Flat`) or `\n` + indent (`Break`).
- `HardLine` always breaks and forces any enclosing `Group` to `Break`.
- `Group(d)` checks `fits(max_width - col, probe)` with `d` in `Flat` mode **plus the trailing stack** up to the next `Break` newline, counting trailing `;` or `)` in the line budget.

```text
Group( [ "let x =", Nest(2, [ Line, "a", Nest(2, [ Line, "+ b" ]) ]), ";" ] )
   │
   ├── fits(width - col)? ──yes──▶  let x = a + b;
   │
   └── no ──────────────────────▶  let x =
                                     a
                                       + b;
```

Two rules guarantee idempotence (`format(format(src, w), w) == format(src, w)`): `to_doc` depends solely on the AST and comment positions (ignoring input whitespace), and comments attach deterministically (leading before a node, trailing on a statement's end line or `{` line, inner block comments before `}`, and EOF comments). A `pending_indent` counter flushed only before non-empty text prevents trailing spaces on blank lines.

### 2.3 Linting & Non-Overlapping Autofix Composition

`lint_program` walks lexical scopes and emits `LintDiagnostic { code, message, severity, span, edits }`:

- `unused-let`: flags unreferenced `let`s (respecting shadowing and `_` opt-outs); deletes pure initializers only (no `Call`).
- `unreachable-code`: flags statements after `return` or `if`/`else` where both branches return.
- `identity-arithmetic`: simplifies `x + 0`, `0 + x`, `x - 0`, `x * 1`, `1 * x`, `x / 1`, `x && true`, `true && x`, `x || false`, `false || x`, and pure `x * 0` / `0 * x`.
- `redundant-parens`: strips unnecessary parens while preserving grouping like `a - (b + c)` and `a - (b - c)`.
- `double-negation`: collapses `!!x`, `!(!x)`, and `-(-x)`.

`apply_edits(src, edits)` validates bounds and UTF-8 boundaries, sorts edits, and rejects overlaps (`EditError::OverlappingEdits`). `lint_program` resolves conflicting edits in rule-priority order (`unreachable-code` > `unused-let` > expression rules), clearing overlapping lower-priority edits so all returned `edits` compose cleanly.

### 2.4 Hand-Rolled JSON, Framing, and Incremental LSP Loop

```text
Editor ──▶ Content-Length: N\r\n\r\n{jsonrpc} ──▶ LspServer::handle_raw
                                                     │
  ├── initialize / shutdown / exit     ──▶ capabilities / null / exit flag
  ├── didOpen / didChange / didClose   ──▶ splice text -> parse_lossy -> lint_program
  │                                        └─▶ emit textDocument/publishDiagnostics
  └── textDocument/hover | definition  ──▶ LineIndex::offset -> SymbolIndex::lookup
```

`decode_lsp_message` parses `\r\n` headers case-insensitively for `Content-Length` and reads exact UTF-8 bytes (`Ok(None)` only on clean EOF at a message boundary). `LspServer` applies sequential `didChange` entries (both incremental `range` splices and full-text replacements), re-analyzes the buffer, hoists `fn` definitions for forward calls, infers basic `Int`/`Bool` types on untyped `let`s, and serves `hover` and `definition`.

### 2.5 Failure Modes & Edge Cases

- **UTF-16 surrogate split:** `LineIndex::offset` returns `None` inside a 2-unit surrogate pair; `apply_edits` rejects mid-codepoint spans with `InvalidCharBoundary`.
- **Overlapping autofix edits:** Compound code like `let dead = (1 + 0);` triggers multiple diagnostics while keeping the combined `edits` 100% disjoint.
- **Impure side effects:** `let x = call();` and `call() * 0` never emit edits that drop calls.
- **Staircase indentation:** `Nest(2, ...)` wraps only `[Line, op, " ", right]` so chained binary ops align at one continuation level.
- **Malformed LSP frames:** Truncated bodies return `ProtocolError::Io`, missing `Content-Length` returns `MissingContentLength`, bad JSON returns `-32700`, and unknown methods return `-32601`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 10-05
```

Inspect `work/10-05/src/` (`lib.rs`, `span.rs`, `ast.rs`, `parser.rs`, `formatter.rs`, `linter.rs`, `json.rs`, `lsp.rs`) and implement the full public API (re-exported at the `devtool` crate root):

1. **Coordinates (`span.rs`):** `Span::overlaps`, `LineIndex::{new, line_count, line_of, position, offset, range, span}`.
2. **Parser (`parser.rs`):** `parse(src) -> Result<Program, Vec<ParseError>>` and `parse_lossy(src) -> (Program, Vec<ParseError>)` preserving `ExprKind::Paren` and `Comment` trivia with statement-level error recovery.
3. **Formatter (`formatter.rs`):** `Doc::render(&self, max_width: usize) -> String` and `format(src: &str, max_width: usize) -> Result<String, Vec<ParseError>>`.
4. **Linter (`linter.rs`):** `apply_edits(src, edits) -> Result<String, EditError>`, `lint_program(src, program) -> Vec<LintDiagnostic>`, `lint(src) -> Result<Vec<LintDiagnostic>, Vec<ParseError>>`, and `fix(src) -> Result<String, Vec<ParseError>>`.
5. **JSON & LSP (`json.rs`, `lsp.rs`):** `parse_json`, `JsonValue::to_json`, `encode_lsp_message`, `decode_lsp_message`, and `LspServer::{new, is_shutdown, should_exit, document_text, open_documents, handle_raw, handle_message, run_stdio}`.

Constraints: safe Rust, edition 2021, zero external crates (`std` only; no `serde`).

Run the test suite:

```bash
./learn test 10-05
```

---

## 4. Further Reading

- Philip Wadler, "A Prettier Printer" (*The Fun of Programming*, 2003 / 1998 technical report).
- Christian Lindig, "Strictly Pretty" (2000) — stack-based linear-time Wadler rendering.
- Microsoft, *Language Server Protocol Specification (3.17)* — Base Protocol (`Content-Length` framing) and Text Document Synchronization.
- Aleksey Kladov (*matklad*), "Resilient LL Parsing Tutorial" & rust-analyzer architecture notes on lossless syntax trees and incremental analysis.
