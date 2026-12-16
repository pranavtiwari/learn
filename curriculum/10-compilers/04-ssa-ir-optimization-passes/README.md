# Lesson 10-04: Intermediate Representation (SSA) & Core Optimization Passes

**Track:** `10-compilers` | **Difficulty:** L3 (Systems Engineer) | **Language:** Rust | **Est. Time:** 105 min

> Reference: Cytron et al., "Efficiently computing static single assignment form" (1989); Wegman & Zadeck, SCCP (1991) by name. This lesson redefines a minimal AST in `src/lib.rs` instead of importing 10-01/10-02 code, so it stands alone (no loops/calls in the source language — structured `if` only).

---

## 1. Why This Matters

Optimizers love SSA because every value is defined exactly once: dataflow facts ("this value is the constant 4", "nobody uses this") become trivial set operations instead of flow-sensitive guesswork. LLVM, GCC, and every serious JIT lower to SSA CFGs for the same reason. This lesson builds the whole loop end-to-end — AST → SSA CFG with phi nodes, a fixed-point optimizer (constant folding, copy propagation, common-subexpression elimination, dead-code and dead-block elimination), and two interpreters whose agreement on every input *is* the correctness argument.

---

## 2. Core Mental Model

### 2.1 SSA CFG shape

`IrFunction { name, params: Vec<(String, ValueId)>, blocks, entry }`. Params own ids `0..n-1`; every instruction defines exactly one fresh `ValueId`. Booleans are `i64` (`1`/`0`); comparisons produce them, `Branch` tests `!= 0`. A `Phi { dest, inputs: Vec<(BlockId, ValueId)> }` at a merge block picks the input whose predecessor block just executed. Lowering threads an `name -> ValueId` map: `Let` rebinds the map (shadowing = overwriting), `If` clones the map per branch and joins with a phi. There are deliberately no loops or calls — phi construction for structured `if` (entry → then/else → merge) is the complete algorithm here.

```text
entry ──cond──┬─> then ──tv──┐
              └─> else ──ev──┴─> merge: v = phi[(then,tv),(else,ev)] -> Return(v)
```

### 2.2 The optimizer pipeline (iterated to a fixed point)

1. **Constant folding** — a `Binary`/`Unary` whose operands are known constants becomes `Const` (via a global const map; phis whose inputs are all the same constant degenerate to `Const`, single-input phis to `Copy`). A `Branch` on a constant becomes a `Jump`. Algebraic identities: `x+0`, `x-0`, `x*1`, `x/1` → `Copy`; `x*0` → `Const 0`.
2. **Copy propagation** — chase `Copy` chains and rewrite every use (operands, phi inputs, branch conditions, returns) to the root value.
3. **Local CSE** — within one block, a repeated pure `Binary`/`Unary` (commutative ops canonicalized) becomes a `Copy` of the first result. Restricted to one block because only there does the first computation dominate the second.
4. **DCE** — backward marking from terminators and live phis; unmarked instructions/phis are deleted. **Trap preservation:** `Divide`/`Modulo` are effectful — never folded when the divisor is `0`, never deleted even if unused, so `let d = 10/0; 42` still traps after optimization.
5. **Cleanup** — unreachable-block removal (block ids renumbered, phi inputs filtered to live predecessors) and jump threading (a `Jump` to a block that only jumps is retargeted).

Steps repeat until the IR stops changing (compared via `Debug` rendering, max 8 rounds).

### 2.3 Parity is the spec

`eval_expr` (tree-walking reference over the AST) and `eval_ir` (CFG interpreter: parallel phi assignment per predecessor, 10,000-step limit) must agree on every input — including errors (`DivisionByZero`, arity). `optimize` must preserve that agreement. Arithmetic wraps (`i64`); division/modulo by zero traps in both interpreters. Hand-built malformed IR (undefined values, missing phi inputs, infinite loops) yields `EvalError::InvalidIr` / `StepLimitExceeded`, never a panic.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 10-04
```

Open `work/10-04/src/lib.rs` and implement the exact public API:

1. **AST/IR types** — `BinOp`, `UnaryOp`, `Expr`, `Instruction`, `Terminator`, `Phi`, `BasicBlock`, `IrFunction` (+ `get_block`, `instruction_count`, `phi_count`) exactly as in the starter.
2. **Errors** — `EvalError`, `LowerError` with `Display`.
3. **Lowering** — `lower(name, params, body)` per §2.1 (duplicate params / unbound vars are `LowerError`s).
4. **Interpreters** — `eval_expr(expr, env)` and `eval_ir(func, args)` per §2.3.
5. **Optimizer** — `optimize(func)` per §2.2.

Constraints: safe Rust only, std only (zero dependencies; package/lib name `ssair`, edition 2021). The optimizer must be semantics-preserving — when in doubt, keep the trap.

Run the tests:

```bash
./learn test 10-04
```

---

## 4. Further Reading

- Ron Cytron et al., "Efficiently computing static single assignment form and the control dependence graph" (TOPLAS 1991).
- Mark Wegman & F. Kenneth Zadeck, "Constant propagation with conditional branches" (POPL 1991) — SCCP.
- Keith Cooper & Linda Torczon, *Engineering a Compiler* — SSA construction and optimization chapters.
- Chris Lattner, "LLVM: A Compilation Framework for Lifelong Program Analysis & Transformation" (CGO 2004).
