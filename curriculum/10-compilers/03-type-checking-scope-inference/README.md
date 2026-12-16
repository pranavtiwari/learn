# Lesson 10-03: Static Type Checking, Scope Resolution & Type Inference

**Track:** `10-compilers` | **Difficulty:** L3 (Systems Engineer) | **Language:** Rust | **Est. Time:** 90 min

> Reference: Milner (1978) HM inference, Dunfield & Krishnaswami bidirectional typing (POPL 2013) by name; this lesson redefines a minimal spanned AST in `src/lib.rs` instead of importing 10-01 code, so it stands alone.

---

## 1. Why This Matters

A resolver and a type checker are the cheapest bug-catchers a language has: they turn "undefined variable at 3 a.m. in production" into a diagnostic at the exact span before execution. Scope resolution answers *which* binder each occurrence refers to (shadowing, capture depth); Hindley-Milner inference answers *what type* it must have, with no annotations, by unification. The subtle parts — generalizing `let`-bound polymorphism without leaking environment variables, and the **occurs check** that rejects `fn(x) { x(x) }` instead of building an infinite type `a = a -> a` — are exactly what this lesson isolates.

---

## 2. Core Mental Model

### 2.1 Resolution: bindings, references, depth, index

`resolve(expr) -> Result<ResolutionTable, Vec<Diagnostic>>` walks the tree with an environment stack. Every `let`/param creates a `Binding { id, name, span, index, function_depth, kind }`; every `Var` creates a `Reference { span, name, binding_id, depth, index }`. The search is innermost-first, so shadowing falls out naturally. `index` is the slot within the enclosing *function* (params first, then `let`s in traversal order; counters reset at each `fn`). `depth` counts `fn` boundaries between reference and binder (`0` = same function, `1` = captured from one function out). A `let`'s value is resolved **before** its binding becomes visible (no recursion). All unbound variables are collected (code `unbound-variable`), not just the first. Unused `let` bindings (not params) become `warning [unused-variable]` diagnostics in `table.warnings`. `table.lookup(span)` / `lookup_by_start(start)` return the `Resolution { binding_id, depth, index }` for an occurrence.

```text
fn(a) { fn(b) { a + b } }
  a: Binding{index 0, fn-depth 1}  ref depth=1 index=0   <- capture
  b: Binding{index 0, fn-depth 2}  ref depth=0 index=0
```

### 2.2 Types, substitution, unification, occurs check

`Type::{Int, Bool, Str, Tuple(Vec), Fn{params, ret}, Var(u32)}`. The checker keeps one global substitution map; `prune` ( `Substitution::apply` ) chases var→type→… chains. `unify(a, b, span)` binds fresh vars, recurses structurally, and — before binding `v := t` — runs the **occurs check**: if `v` occurs in the pruned `t`, fail with code `infinite-type` (message contains "occurs"). Operators: arithmetic/comparison operands must be `int` (`+` is int-only; string literals typecheck but do not add), `&&`/`||`/`!` bools, `==`/`!=` unify both sides at any shared type. `if` requires a bool condition and equal branch types. Calling a non-function, tuple arity, and argument-count mismatches are `type-mismatch` / `arity-mismatch` at the relevant span.

### 2.3 HM generalization and bidirectional checking

`let x = v; body` types `v`, **generalizes** the free variables of its type that are not free in the environment into a `Scheme`, and each use *instantiates* fresh copies — this is why `let id = fn(x){x}; (id(1), id(true))` has type `(int, bool)`. Variables free in the environment are never quantified (that would wrongly split a param's type). `check_with_expected(expr, expected)` runs the bidirectional direction: `Fn`/`If`/`Let`/`Tuple` check structurally against the expected type (params/branches inherit it), everything else synthesizes then unifies. `infer` returns the pruned type (internal var ids — render canonically with `format_type(ty, &Substitution::new())`, which renames free vars `a, b, …` in first-appearance order, e.g. `fn(int) -> (a, a)`). `check` returns `TypedProgram { ty, resolutions, substitutions }` with `ty` fully pruned; `type_string()` renders it.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 10-03
```

Open `work/10-03/src/lib.rs` and implement the exact public API:

1. **AST/diagnostics** — `Span`, `Param`, `Expr` (all variants), `Severity`, `Diagnostic::{error, warning}` + `Display`, exactly as in the starter.
2. **Resolver** — `BindingKind`, `Binding`, `Resolution`, `Reference`, `ResolutionTable::{lookup, lookup_by_start}`, `resolve` per §2.1.
3. **Types** — `Type`, `Substitution::{new, apply}`, `format_type` per §2.2–2.3.
4. **Checker** — `TypedProgram::{type_string}`, `infer`, `check`, `check_with_expected` per §2.2–2.3, with codes `unbound-variable`, `infinite-type`, `type-mismatch`, `arity-mismatch`, `unused-variable`.

Constraints: safe Rust only, std only (zero dependencies; package/lib name `typecheck`, edition 2021). Never panic on ill-typed or unbound input — every failure is a span-carrying `Diagnostic`.

Run the tests:

```bash
./learn test 10-03
```

---

## 4. Further Reading

- Robin Milner, "A theory of type polymorphism in programming" (1978) — HM inference.
- Joshua Dunfield & Neelakantan R. Krishnaswami, "Complete and Easy Bidirectional Typechecking for Higher-Rank Polymorphism" (ICFP 2013).
- *Programming Language Foundations* (Software Foundations) — accessible unification/occurs-check treatment.
- The Rust Reference, "Type system" — how a production compiler scopes inference.
