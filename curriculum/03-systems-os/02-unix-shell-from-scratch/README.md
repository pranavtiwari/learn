# Lesson 03-02: Processes, Virtual Memory & Unix Shell from Scratch

**Track:** `03-systems-os` | **Difficulty:** L2 (Builder) | **Language:** Rust | **Est. Time:** 90 min

> Unix-only: this lesson targets macOS/Linux. Platforms without `fork`/`exec` semantics (e.g. Windows) are out of scope.

---

## 1. Why This Matters

Every shell prompt, CI runner, container entrypoint, and process supervisor is, at its core, this lesson: parse a line, wire up file descriptors, spawn processes, wait for them, and report exit codes. Understanding it demystifies what happens under `docker exec`, systemd units, and your IDE's terminal.

The hard part is not running one command — it is the **plumbing**: who reads from whom, who writes where, which process changes directory, and who reaps the dead. A shell is the smallest program where process lifecycle, descriptor wiring, quoting, and job control all collide. Build one correctly and `fork`/`exec`/`waitpid`, pipes, and `dup2` stop being incantations and become mechanisms you can trace.

---

## 2. Core Mental Model

### 2.1 Process lifecycle: spawn, wire, wait, reap

A Unix shell repeatedly runs this loop:

1. **Parse** the line into a pipeline of commands, each with argv and redirects.
2. **Fork + exec** one child per pipeline stage. In Rust, `std::process::Command::spawn` does fork+exec (via `posix_spawn` where available) — but the child *inherits your descriptors* unless you configure its stdin/stdout/stderr, which is exactly the wiring step below.
3. **Wire** each child's fd 0/1/2 before it execs (this is what `dup2` does in C; `Stdio` config does it for you).
4. **Wait** for foreground children (`waitpid`) and read the exit status: `code >> 8` if it exited, or `128 + signal` if killed. Rust exposes this as `ExitStatus::code()` / unix `signal()`.
5. **Reap** finished background children with non-blocking `waitpid(WNOHANG)` — otherwise they linger as **zombies**: dead process-table entries holding only a pid and exit status until a parent collects them.

Builtins (`cd`, `exit`, `wait`, `jobs`, …) must run **in the shell process itself**: a child calling `chdir`/`exit` and then dying changes nothing in the parent, and nobody would see it.

### 2.2 Pipes & `dup2` wiring

A pipeline `a | b | c` is two anonymous pipes. The kernel rule is: each pipe's write end becomes the previous stage's stdout, its read end becomes the next stage's stdin (`dup2` onto fd 1 / fd 0 in the child):

```text
                    pipe(2)                    pipe(2)
  echo ──stdout──► [ write end ──read end ] ──► cat ──stdout──► [ write end ──read end ] ──► wc
    fd1            (echo's fd1 = dup2(pipe_w,1))    fd0=dup2(pipe_r,0)   ...
  terminal                                                            terminal

  Rust std::process equivalent:
    stage0.stdout = Stdio::piped()              // Command creates a pipe
    stage1.stdin  = Stdio::from(stage0.stdout.take())
    stage2.stdin  = Stdio::from(stage1.stdout.take())
    last stage.stdout = file (for >) or inherit
```

Key consequences:

- The **pipeline's exit status is the last stage's** (POSIX default; `pipefail` shells differ).
- A stage's stdout pipe has no reader once the next stage dies/redirects — writers get `SIGPIPE` (Rust programs ignore it, so they see `EPIPE` errors instead).
- **Explicit redirects win over pipes.** If a middle stage carries its own `>` or `<`, that file replaces the pipe end for that stage; the unused pipe end must be dropped or the peer blocks forever waiting for EOF.

### 2.3 Redirections

`< file` opens `file` read-only and `dup2`s it onto fd 0. `> file` opens with `O_CREAT|O_WRONLY|O_TRUNC` onto fd 1; `>> file` uses `O_APPEND` instead of truncating. Redirections are applied **left-to-right per stage, after pipe wiring**, which is why an explicit redirect overrides the pipe. A redirect whose file cannot be opened fails that command (status `1`) — the stage is never spawned.

### 2.4 Quoting & expansion

The lexer walks the line once, tracking three modes:

- **Unquoted:** whitespace separates words; `|`, `>`, `>>`, `<`, `&` are operators *even adjacent to words* (`echo hi>f` is `echo`, `hi`, `>`, `f`); `\x` yields literal `x`; `#` at a word start comments out the rest of the line (`a#b` is one word).
- **Single quotes:** fully literal — no escapes, no expansion.
- **Double quotes:** literal except `\"` and `\\` are escape sequences.

Adjacent fragments concatenate: `a'b'"c"` is one word `abc`.

`$VAR` / `${VAR}` expansion happens at **execution time**, not parse time: `parse_pipeline` preserves raw `$HOME` in argv, and the executor expands using the process environment (undefined → empty; `$` before a non-name char stays literal). Documented limitation: expansion runs on the already-parsed word, so it cannot distinguish quoted from unquoted `$` — `echo '$HOME'` *will* expand in this shell. Real shells track quoting into this step; we accept the simplification and say so in the API docs.

### 2.5 Job control & signals

A trailing `&` runs the pipeline without waiting: the shell records a `Job { pid, command_line }`, reports status `0`, and reaps it later — lazily, at the start of the next `execute_line`, via non-blocking `try_wait` polls (`reap_jobs`). `jobs` lists live jobs as `<pid> <command line>`; `wait` blocks until all background jobs finish.

What we deliberately simplify: there is no process-group/`setpgid` management, no terminal IO redirection between jobs, and no signal forwarding. In a real interactive shell, pressing Ctrl-C sends `SIGINT` to the foreground **process group**, the shell ignores it while waiting (`waitpid` returns `EINTR`), and the child dies — separating shell and child into different process groups so the signal does not kill the shell too. Background jobs here are not stopped/resumed (`fg`/`bg`/`SIGTSTP` are out of scope).

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 03-02
```

Open `work/03-02/src/lib.rs` and implement the public API (signatures and types are given; bodies are `todo!()`):

1. **`ParseError`** — `UnterminatedQuote`, `EmptyInput`, `EmptyPipelineStage`, `MissingRedirectTarget`, `UnexpectedToken(String)`, with `Display` and `std::error::Error`.
2. **`Redirect` / `RedirectKind`** (`Stdin`, `Stdout`, `Append`), **`Command`** (`argv`, `redirects`), **`Pipeline`** (`stages`, `background`).
3. **`parse_pipeline(line)`** — pure parser implementing §2.4's lexer rules plus: trailing `&` ⇒ `background`; empty/whitespace/comment-only ⇒ `EmptyInput`; any stage with zero argv (leading/trailing/doubled `|`) ⇒ `EmptyPipelineStage`; `>`/`>>`/`<` without a following target word ⇒ `MissingRedirectTarget`; unterminated quote ⇒ `UnterminatedQuote`. No `$` expansion here.
4. **`expand_word(word, env)`** — expand `$VAR`/`${VAR}` via the supplied lookup; undefined ⇒ empty; `$` before a non-name char stays literal.
5. **`Shell`** — `new` (cwd = process cwd), `cwd()`, `last_status()`, `should_exit()`, `jobs()`, `reap_jobs()` (non-blocking; returns `(pid, status)` of finished jobs), and `execute_line(line) -> Result<i32, ShellError>`:
   - `Err` **only** for parse errors (`ShellError::Parse`). Runtime failures return `Ok(status)`: spawn failure/command-not-found ⇒ `127`, redirect-open failure and `cd` failure ⇒ `1`, signal-killed ⇒ `128 + signal`.
   - **Builtins** (single-stage only; run in-process): `cd [dir]` (no arg ⇒ `$HOME`; updates shell cwd *and* process cwd), `pwd`, `echo args…` (join with spaces + `\n`, no flags), `exit [code]` (default: last status), `jobs`, `wait` (reap all background jobs, return last job's status, else `0`). Output-producing builtins honor `>`/`>>` redirects by writing there instead of stdout.
   - **External pipelines:** expand env in argv/redirect targets, wire stages per §2.2–2.3, children run with cwd = shell cwd, wait for all stages, status = last stage's.
   - **Background:** spawn without waiting, record a `Job` (pid = last stage), status `0`; finished jobs are reaped lazily at the start of each `execute_line` and by explicit `reap_jobs`/`wait`.
   - `ShellError::{Parse, Io}` with `Display`/`Error`/`From` conversions.

Constraints: safe Rust only (no `unsafe`), std only (no external crates), unix-only is fine.

Run the tests:

```bash
./learn test 03-02
```

---

## 4. Further Reading

- W. Richard Stevens & Stephen Rago, *Advanced Programming in the UNIX Environment* (APUE) — Ch. 8 (process control), Ch. 10 (signals), Ch. 15 (pipes and FIFOs).
- Remzi Arpaci-Dusseau & Andrea Arpaci-Dusseau, *Operating Systems: Three Easy Pieces* (OSTEP) — Ch. 4–8 (the process abstraction, fork/exec/wait), Ch. 13 (address spaces).
- POSIX.1 Shell & Utilities specification (pubs.opengroup.org) — the grammar this parser approximates, plus `wait`/`jobs` exit-status conventions.
- The Rust `std::process` documentation — `Command`, `Stdio`, `Child::try_wait`, and unix `ExitStatusExt` as the fork/exec/waitpid mapping.
