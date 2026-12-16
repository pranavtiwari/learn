# Lesson 10-02: Bytecode Compiler & Stack-Based Virtual Machine

**Track:** `10-compilers` | **Difficulty:** L3 (Systems Engineer) | **Language:** Rust | **Est. Time:** 105 min

> Reference: Nystrom, *Crafting Interpreters* ch. 14–25 (clox bytecode VM, closures) by name; this lesson redefines a minimal AST in `src/lib.rs` instead of importing 10-01 code, so it stands alone.

---

## 1. Why This Matters

A tree-walk interpreter re-derives control flow on every step and cannot outrun its own recursion in the host. Real language runtimes (CPython, Lua, JVM/bytecode, Lox's clox) lower trees once into a flat instruction stream, then execute with a tight dispatch loop over an explicit value stack. That split buys three things you will build here: **patchable jumps** for `if`/`while`/`&&`/`||`, **call frames** that turn recursion into data (with a hard depth cap instead of a host stack overflow), and **closures/upvalues** that capture locals by reference so a counter outlives the block that created it.

---

## 2. Core Mental Model

### 2.1 Chunks, constants, and jump patching

Each function compiles to a `Chunk { code: Vec<Op>, constants: Vec<Value> }`. Instructions are one enum `Op` each (a teaching ISA, not bytes). `Constant(u16)` indexes the pool; `add_constant` **dedups scalar constants** (ints/bools/strings/nil) and never dedups functions. Forward jumps (`Jump`, `JumpIfFalse`, `JumpIfTrue`) store a `u16` offset relative to the *next* instruction; the compiler emits `0`, remembers the index, and `patch_jump` rewrites it once the target is known (`target - (idx + 1)`). `Loop(off)` jumps backward by `off` from the next instruction. `JumpIfFalse`/`JumpIfTrue` **peek** (do not pop) and require a `Bool` on top — branches `Pop` the condition explicitly, which is exactly how stack corruption usually starts if you get it wrong.

```text
if c { T } else { E }            while c { B }
  <c>                              L0: <c>
  JumpIfFalse -> else              JumpIfFalse -> exit
  Pop                              Pop
  <T>                              <B>
  Jump -> end                      Loop -> L0
else: Pop                          exit: Pop
  <E>
end:
```

### 2.2 Stack, frames, and locals

The VM stack holds one `Rc<RefCell<Value>>` **cell** per slot. Slot 0 of a frame is the callee itself; params are slots `1..=arity`, then `let`s in declaration order. `GetLocal` pushes a *clone* into a fresh cell; `SetLocal` writes through the existing cell (which is why closures alias correctly). A `Call(n)` frame records `slots_base` (index of callee cell) + `ip`; `Return` pops the result, truncates the stack to `slots_base`, and pushes the result. Falling off a function body returns `Nil`. Max 64 frames / 1024 stack cells: exceeding either is `VmError::StackOverflow`, never a crash.

### 2.3 Closures and upvalues

`Op::Closure(const_idx, descs)` wraps the template function constant with captured cells. Each `UpvalueDesc { is_local, index }`: `is_local` grabs the stack cell at `frame.slots_base + index` (the cell is reference-counted, so it survives the `Pop` at block exit and `SetUpvalue` writes are visible to every closure sharing it); otherwise it forwards the enclosing closure's upvalue at `index`. The compiler resolves names local → upvalue (recursively through enclosing contexts) → global. A local recursive `fn` works because the closure's own cell is pushed first, then captured as the self-slot. `GetUpvalue`/`SetUpvalue` read/write the captured cell; `SetUpvalue` leaves the value on the stack (assignment is an expression whose value is the assigned value).

### 2.4 Semantics and errors

Arithmetic is wrapping `i64` (`i64::MAX + 1 == i64::MIN`); `+` also concatenates two strings. Everything else mixed-type is `VmError::TypeError(msg)`. `/` and `%` by zero are `VmError::DivisionByZero`. `<`/`<=`/`>`/`>=` compile to `Less`/`Greater` plus `Not` where needed; equality across kinds is `false` (no error). `&&`/`||` short-circuit and require bools. Conditions require bool. Calling a non-function is `NotCallable(rendered)`, wrong arity is `ArityMismatch { expected, got }`, unknown globals are `UndefinedVariable(name)`, malformed hand-built chunks give `InvalidChunk(msg)`. On any VM error, `vm.last_stack_trace()` lists enclosing function names innermost-first. Compile errors: duplicate param/local in one scope, reading a local in its own initializer, >255 params/args/locals. `Print` pops a value into `vm.output()` (strings unquoted, functions `<fn name>`).

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 10-02
```

Open `work/10-02/src/lib.rs` and implement the exact public API:

1. **AST** — `BinOp`, `UnaryOp`, `Expr` (incl. `Assign { name, value }`), `Stmt` exactly as in the starter.
2. **Bytecode** — `UpvalueDesc`, `Op`, `Chunk::{new, write, add_constant, disassemble}` per §2.1.
3. **Values** — `FunctionObject { name, arity, chunk, upvalue_count, upvalues }`, `Value::{Int, Bool, Str, Nil, Function}`, `format_value`.
4. **Errors** — `CompileError { message }`, `VmError` (all variants in the starter) with `Display`.
5. **Compiler** — `Compiler::{new, compile}`, `compile_program(program) -> Result<Rc<FunctionObject>, CompileError>` per §2.2–2.3.
6. **VM** — `Vm::{new, run, run_chunk, define_global, get_global, output, last_stack_trace}`, plus `interpret(program, &mut vm)` (compile errors surface as `VmError::InvalidChunk`).

Constraints: safe Rust only, std only (zero dependencies; package/lib name `bytecodevm`, edition 2021). Hand-built chunks must error, never panic.

Run the tests:

```bash
./learn test 10-02
```

---

## 4. Further Reading

- Robert Nystrom, *Crafting Interpreters* — clox compiler/VM chapters this ISA mirrors.
- Lua 5.x reference manual — register/stack VM design trade-offs vs. this stack ISA.
- CPython `ceval.c` overview — frame/stack invariants in a production stack interpreter.
- Russ Cox, "Virtual Machines" (based on Lua bytecode) — why stack bytecode won.
