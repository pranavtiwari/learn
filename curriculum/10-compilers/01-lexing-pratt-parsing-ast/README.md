# Lesson 10-01: Lexing, Recursive-Descent Parsing & ASTs

**Track:** `10-compilers` | **Difficulty:** L2 (Builder) | **Language:** Rust | **Est. Time:** 75 min

> Reference: `Crafting Interpreters` (Lox) by name for the tree-walk interpreter shape; Pratt's 1973 paper for top-down operator precedence.

---

## 1. Why This Matters

Every compiler, query planner, config loader, and expression evaluator starts the same way: turn a string into tokens, tokens into a tree, then walk the tree. The hard parts are never the happy path — they are *where* an error is (a span a human can act on), *how many* errors you can report at once, and *which* grouping `a + b * c` gets. A span-tracking lexer plus a Pratt parser answers all three with a small, composable design: the lexer never panics on bad input, the parser recovers at statement boundaries, and precedence is data (a binding-power table), not a tower of mutually recursive functions. This is the same skeleton underneath production parsers from Lox to Rust itself.

---

## 2. Core Mental Model

### 2.1 Lexing with spans and recovery

A `Span { start, end, line, col }` uses **byte offsets** (`start` inclusive, `end` exclusive), a 1-based `line`, and a 1-based `col` counting **bytes** from the line start (equal to the character column for ASCII; document/tests assume ASCII). Keywords are `let fn return if else while true false`; identifiers are `[A-Za-z_][A-Za-z0-9_]*` (so `letter` is one identifier, not `let` + `ter`). Operators use longest match: `==` before `=`, `<=`/`>=`/`!=`/`&&`/`||` before their singles (a lone `&`/`|` is a lex error). Decimal integers parse to `i64`; overflow is a lex error whose message contains `overflow`. Strings are double-quoted with escapes `\" \\ \n \t` (`\r` also accepted); a raw newline or EOF before the closing quote is an *unterminated string* error spanned at the string's start, recovering at the newline/EOF. `//` line comments are skipped.

`tokenize` collects **all** lex errors: a bad character is skipped and lexing continues, an overflowing/unterminated token is dropped, and if any error occurred the result is `Err(Vec<LexError>)` (no partial token list).

### 2.2 Pratt parsing: precedence as binding powers

Recursive descent for expressions usually needs one function per precedence level. Pratt parsing collapses that into `parse_expr(min_bp)`: parse a prefix (primary or unary), then loop consuming infix/postfix operators whose binding power is `>= min_bp`. Left-associative operators recurse with `level + 1` (so the same level is picked up by the caller's loop, giving left grouping); assignment recurses with its own level (right grouping: `a = b = 7`).

```text
Pratt precedence (loosest -> tightest)         example
------------------------------------------------------------
1  =            right-assoc, Var target only   a = b = 7
2  ||                                              a || b
3  &&                                              a && b
4  ==  !=                                          a == b
5  <  <=  >  >=                                    a < b
6  +  -                                            a + b
7  *  /  %                                         a * b
8  prefix -  !          (unary)                   -a * b == (-a) * b
9  call postfix  ( ... )                           f(a)(b)
   primary: literals, vars, ( expr )
```

Consequences: `1 + 2 * 3` groups as `1 + (2 * 3)`; `10 - 3 - 2` groups left as `(10 - 3) - 2`; `a < b < c` groups as `(a < b) < c` (parses fine, fails at runtime with a type error — do not special-case it). A unary operand parses at `BP_UNARY`, so `-f()` and `-x` work but `-a * b` is `(-a) * b`.

### 2.3 Statements vs expressions, and error recovery

Statements: `let name (= expr)? ;`, `return expr? ;`, `fn name(params) { body }`, `if expr block (else block)?`, `while expr block`, `block`, and expression statements. Semicolons after `let`/expression/`return` statements are **required**; a missing one is an error spanned at the offending token. `if`/`while` conditions are expressions terminated by `{` (prints add parentheses). `fn` definitions are statements (allowed in any block); duplicate parameter names are allowed (later wins).

On a statement parse error the parser **synchronizes**: skip tokens until after the next `;`, or stop at `}`/EOF, then continue with the next statement. Multiple independent errors are collected; if any occurred, `parse_program` returns `Err(Vec<ParseError>)`. Lex errors short-circuit into parse errors with the same spans/messages.

### 2.4 AST, scoping, and evaluation

The AST is plain owned enums (`Expr`, `Stmt`, `Program`) deriving `Debug + Clone + PartialEq` — `Box` breaks the infinite-size recursion, and `PartialEq` lets tests assert exact tree shapes. Blocks push a scope; `let` binds in the current scope; assignment writes the nearest enclosing binding (error if none). `if`/`while` conditions must be `Bool` (`TypeError` otherwise). Arithmetic is `i64` **wrapping** (documented overflow wraps, e.g. `i64::MAX + 1 == i64::MIN`) except division/modulo by zero → `DivisionByZero`. `+` also concatenates two strings; other mixed-type arithmetic/comparisons are `TypeError`. `==`/`!=` across different value kinds are simply `false`/`true` (no error). `&&`/`||` short-circuit and require booleans; `!` requires bool, unary `-` requires int.

Functions **capture nothing**: a call runs the body with a fresh local scope (parameters bound there, duplicates: later wins) stacked on the global scope only — recursion and global reads work, caller locals do not leak in. Wrong argument count or calling a non-function is a `TypeError`. `eval_program` returns the last executed statement's value (expression value, `let` init or `Nil`, or a top-level `return` value, which stops the program), else `Nil`; falling off a function body returns `Nil`.

### 2.5 Canonical printing

`print_program` joins statements with `\n` (no indentation; block bodies are lines as-is between `{`/`}`). Binary, unary, and assignment expressions are **fully parenthesized** — `(l op r)`, `(-x)`/`(!x)`, `(x = v)` — with operator symbols `+ - * / % == != < <= > >= && ||`. Calls print as `f(a, b)`; strings are re-quoted with `\" \\ \n \t` escapes. Printing is canonical-ish: `parse(print(p))` evaluates identically and printing is idempotent, even though comments/whitespace are lost.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 10-01
```

Open `work/10-01/src/lib.rs` and implement the public API (signatures are given; bodies are `todo!()`):

1. **Lexer** — `Span`, `TokenKind` (all variants in the starter), `Token`, `LexError` (+`Display`), and `tokenize(src) -> Result<Vec<Token>, Vec<LexError>>` per §2.1, collecting all errors.
2. **AST** — `BinOp`, `UnaryOp`, `Expr`, `Stmt`, `Program`, `ParseError` (+`Display`) exactly as in the starter.
3. **Parser** — `parse_program(src) -> Result<Program, Vec<ParseError>>`: lex errors become parse errors; Pratt expression parsing per §2.2 (`1`=assign right-assoc … `9`=call); statements per §2.3 with required semicolons and synchronization recovery; assignment to a non-`Var` is a parse error.
4. **Printer** — `print_program` (plus `print_expr`/`print_stmt` helpers) per §2.5.
5. **Evaluator** — `Value { Int, Bool, Str, Nil, Function{params, body} }`, `RuntimeError { UndefinedVariable(String), TypeError(String), DivisionByZero }` (+`Display`), and `eval_program` per §2.4.

Grammar (concrete form):

```text
program   := stmt*
stmt      := "let" IDENT ("=" expr)? ";" | "return" expr? ";"
           | "fn" IDENT "(" params? ")" block
           | "if" expr block ("else" block)?
           | "while" expr block | block | expr ";"
block     := "{" stmt* "}"
expr      := assign-expr            // Pratt, binding powers in §2.2
args      := (expr ("," expr)*)?
```

Constraints: safe Rust only, std only (zero dependencies; package/lib name `minilang`, edition 2021), never panic on malformed input — every failure is a span-carrying error value.

Run the tests:

```bash
./learn test 10-01
```

---

## 4. Further Reading

- Robert Nystrom, *Crafting Interpreters* — the Lox lexer/parser/interpreter this lesson is modeled on.
- V. R. Pratt, "Top Down Operator Precedence" (POPL 1973) — the original operator-precedence parsing paper.
- The Rust Reference, "Lexical structure" — longest-match tokenization and span conventions in a production language.
- Matthew Butterick, *Beautiful Racket* (parser chapters) — accessible treatment of Pratt parsing and error recovery.
