# Lesson 03-06: Linux & Production Forensics — FD Leaks, Thread Dumps & Flamegraphs

**Track:** `03-systems-os` | **Difficulty:** L2 (Builder) | **Language:** Rust | **Est. Time:** 75 min

> Reference: Brendan Gregg's flamegraph and perf tooling notes (see Further Reading). All inputs in this lesson are plain text snapshots — no live `/proc` reads — so every test is hermetic.

---

## 1. Why This Matters

When a production service degrades at 3 a.m., you rarely get a clean stack trace or a tidy error. What you get is raw evidence:

- **Thousands of sampled stack traces** — where is CPU actually being spent, and in which call paths?
- **An open file-descriptor table** (`/proc/<pid>/fd`) that keeps growing — is the process leaking sockets, files, or pipes?
- **A thread dump** where half the workers are parked on locks — deadlock, or a thread pool starved by one slow dependency?

This lesson builds the three analyzers behind that triage: folded-stack aggregation into flamegraph hotspots, FD-leak reporting, and wait-for-graph deadlock detection. Each is a small, deterministic text-in/report-out program — the same shape as `perf`, `flamegraph.pl`, `pstack`/`jstack` post-processing, and `ls -l /proc/<pid>/fd` rollups you would script in production.

---

## 2. Core Mental Model

### 2.1 Folded stacks and flamegraphs: width is count

A **folded stack** is one line: a semicolon-separated call path followed by a sample count:

```text
main;serve;handle 12
```

Several counter lines can describe the same path; folding merges them by summing counts. A **flamegraph** renders each path as a horizontal bar whose **width is proportional to its count**, stacked by depth. Two readings matter:

- **Inclusive count** of a frame prefix (e.g. `main;serve`) = samples whose path starts with that prefix — everything underneath it.
- **Self count** of a full path = samples whose path ends exactly there — the function's own time, excluding callees.

A wide, shallow bar with small self count means "expensive because of what it calls"; a wide leaf bar means "this function itself is the hotspot". Sorting by inclusive count surfaces both questions.

```text
Folded stacks                Flamegraph (width = count, depth = stack)
---------------------        ----------------------------------------
main;serve;handle  12        main (18)
main;serve;idle     4          ├─ serve (16)
main;gc             2          │   ├─ handle (12)   <- leaf: self = inclusive
                               │   └─ idle (4)
                               └─ gc (2)
total samples = 18; main inclusive = 18, self = 0
serve inclusive = 16, self = 0;  handle inclusive = self = 12
```

### 2.2 File-descriptor tables: leaks are counts per process

Every open file, socket, pipe, and anon inode consumes one entry in `/proc/<pid>/fd`. A leak is rarely one bad call — it is a process whose table grows monotonically because error paths skip `close`. Diagnosis is aggregation: count entries per PID, break down by kind (`socket` / `file` / `pipe` / other), and flag PIDs above a threshold. The threshold comparison is **strictly greater than** (`total_fds > min_fds`): a process exactly at the threshold is not reported.

### 2.3 Thread dumps and wait-for graphs

A thread dump records, per thread, its state, the lock it is **waiting** on (if any), and the locks it **holds**. From that snapshot build a **wait-for graph**: edge `T -> U` when `T` waits on a lock held by `U`. Then:

- A **cycle** in the graph is a deadlock — no thread in it can ever progress (unless a timeout/watchdog intervenes).
- A thread waiting on a lock **it itself holds** is a self-deadlock, a cycle of length 1.
- Long acyclic chains ending in a running thread are normal contention, not deadlock.
- If *every* pool thread is blocked, the pool is **starved**: requests queue behind a dependency (often one slow lock or downstream call) even though no cycle exists. `blocked_threads` is the first filter for that check.

Cycles are reported **normalized**: rotated so the lexicographically smallest thread name is first, deduplicated, and the list of cycles sorted lexicographically — so the same deadlock always prints identically regardless of dump order.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 03-06
```

Open `work/03-06/src/lib.rs` and implement the public API (signatures are given; bodies are `todo!()`). All functions are pure text/struct transforms — no filesystem, network, or `/proc` access.

1. **Errors** — `ParseError::MalformedLine(String)` and `ParseError::InvalidCount(String)`, each carrying the offending (trimmed) line, with `Display` and `std::error::Error`.
2. **Folded stacks** — `StackSample { frames, count }` and `parse_folded_stacks(input)`:
   - Skip empty/whitespace-only lines.
   - Split each remaining line at its **last** space: left = frames, right = count.
   - Frames split on `;`, each trimmed and non-empty — an empty frame (`a;;b`) is `MalformedLine`.
   - Count parses as `u64` and must be **> 0** — otherwise `InvalidCount`.
   - `fold_samples(samples)` merges identical paths (sum counts), emits lines `"{path} {count}"` sorted lexicographically by path, joined with `\n` plus a trailing `\n`; empty input yields `""`.
3. **Hotspots** — `Hotspot { path, self_count, inclusive_count }`; `compute_hotspots(samples)` credits every prefix path (lengths `1..=frames.len()`) with the sample's count as inclusive, and the full path additionally as self. Sort by inclusive desc, then self desc, then path asc. `top_hotspots(samples, n)` returns the first `n` (`n = 0` → empty).
4. **FD snapshots** — `FdEntry { pid, fd, kind, target }`; `parse_fd_snapshot(input)` parses `"<pid> <fd> <kind> <target...>"` where target is the remainder of the line trimmed (it may contain spaces). Skip empty lines and lines starting with `#`. Missing fields or non-`u32` pid/fd → `MalformedLine`.
5. **Leak reports** — `LeakReport { pid, total_fds, socket_count, file_count, pipe_count, other_count }`; `fd_leak_report(entries, min_fds)` counts per PID by exact kind (`"socket"`, `"file"`, `"pipe"`, anything else is other), includes only PIDs with `total_fds > min_fds`, sorts by total desc then pid asc.
6. **Thread dumps** — `ThreadInfo { name, state, waiting_on, holds }`; `parse_thread_dump(input)` parses lines of **exactly 5 tokens**: `thread <name> <state> waiting=<lock|-> holds=<lock1,lock2|->`. `waiting=-` → `None`; `holds=-` → empty list; wrong token count, missing keyword, or an empty lock in the comma list → `MalformedLine`. Skip empty lines.
7. **Deadlock detection** — `detect_deadlocks(threads)` builds the wait-for graph (edge to each holder of the waited lock, excluding self-edges) and returns each directed cycle as thread names in traversal order, normalized (smallest name first), deduplicated, cycles sorted lexicographically. A thread waiting on a lock it holds yields a one-element cycle `[name]`.
8. **Blocked threads** — `blocked_threads(threads)` returns the names of threads with `waiting_on.is_some()`, sorted ascending.

Constraints: safe Rust only, std only (no external crates), no panics on malformed input — return `ParseError` instead.

Run the tests:

```bash
./learn test 03-06
```

---

## 4. Further Reading

- Brendan Gregg, *Flame Graphs* (brendangregg.com/flamegraphs.html) — folded stacks, self vs. inclusive width, and interpretation.
- Brendan Gregg, *perf Examples* and *Linux Performance Analysis in 60 Seconds* — sampling profilers (`perf record`/`perf script` folded output) and the USE method.
- Linux `proc(5)` — `/proc/<pid>/fd` symlinks (`socket:[inode]`, pipes, deleted files) behind FD-leak triage.
- Oracle, *Java Thread Dump Analyzer (jstack)* documentation — wait-for graphs and deadlock cycle reporting in thread dumps.
