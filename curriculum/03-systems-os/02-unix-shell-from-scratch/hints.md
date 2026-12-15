# Hints for 03-02: Unix Shell from Scratch

## Level 1 — Model the line before executing it
Think in two phases. Phase one is a pure lexer/parser: line → `Pipeline { stages: Vec<Command>, background }`, where each `Command` is `argv` words plus `redirects`. Operators (`|`, `>`, `>>`, `<`, `&`) are tokens of their own, recognized even when glued to words (`echo hi>f`). Phase two is execution: expand `$VAR`s, then either run a builtin in-process or spawn one child per stage and wire them. Keeping parsing pure means every parse error case is testable without spawning anything, and raw `$HOME` survives into argv until execution time.

## Level 2 — Lexer states and pipe wiring
Lex with a single index over `chars`: at top level, whitespace skips, `#` ends the line (comment), and operator chars emit tokens. Inside a word, loop over fragments: a backslash takes the next char literally; a single-quoted fragment copies until the closing `'` (missing closer ⇒ `UnterminatedQuote`); a double-quoted fragment does the same but turns `\"` and `\\` into the escaped char. Fragments concatenate, so `a'b'c` is one word — start a new word only at whitespace/operator boundaries.
For execution, thread one variable: `prev_stdout: Option<ChildStdout>`. Each stage's stdin is its `<` file if present, else `Stdio::from(prev_stdout.take())` if present, else inherit. Its stdout is its `>`/`>>` file if present, else `Stdio::piped()` (not last stage) or inherit (last stage). After `spawn`, set `prev_stdout = child.stdout.take()`. If a stage overrides with an explicit redirect, drop the taken pipe end so nobody blocks on a reader that will never read.

## Level 3 — Statuses, reaping, and the cd trap
Foreground status = **last** stage's status: wait on every child, keep the last code; convert signal deaths with unix `ExitStatusExt::signal()` to `128 + signal`. A `spawn()` error (command not found) must kill and reap already-spawned stages, then report `127` — never leave them running or zombified. Child exit codes also include `1` for redirect-open failures, decided *before* spawn.
Reaping is lazy and non-blocking: `try_wait` each child of each job; only when **all** stages report `Some(status)` is the job finished (report the last stage's pid/status via earlier stored fields). `wait` is the blocking version of the same loop.
Pitfall: `cd` in a child would vanish when the child exits, so `cd` must call `std::env::set_current_dir` in the shell process and update the stored cwd — and tests must save/restore the process cwd around it, since it is global state shared by parallel tests.
