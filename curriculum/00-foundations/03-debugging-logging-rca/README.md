# Lesson 00-03: Debugging, Logging & Root-Cause Analysis

**Track:** `00-foundations` | **Difficulty:** L1 (Foundations) | **Language:** Python | **Est. Time:** 60 min

---

## 1. Why This Matters

Most bugs are not hard because the fix is obscure — they are hard because you cannot *see* what the program did. `print()` debugging leaves scattered, unsearchable text behind; guessing wastes hours. Production engineers instead run a loop: **hypothesize, instrument, observe, narrow** — and afterwards write a root-cause analysis (RCA) that fixes the *cause*, not just the symptom, so the bug class dies permanently.

This lesson builds the small toolkit behind that loop: structured logs you can query, correlation IDs that stitch one request together across every function it touches, binary search to find the first bad state in O(log n) probes, and automatic minimization to a **minimal reproducer** — the smallest input that still fails, which is usually where the real bug becomes obvious.

---

## 2. Core Mental Model

### Hypothesis-Driven Debugging

1. **Reproduce reliably.** If you cannot trigger it on demand, you are guessing.
2. **Write the hypothesis down** before changing anything: "I believe X, because Y. If X is true, then observing Z will confirm it."
3. **Change one variable at a time.** Two simultaneous changes teach you nothing about which one mattered.
4. **Bisect, don't scan** (see below).
5. **Verify the fix against the original reproducer**, then write the RCA: timeline, contributing causes (ask "why?" until you leave the code and reach a process/system gap), and an action item that prevents recurrence.

### Structured Logs vs. `print`

A `print("user failed", user_id)` line is prose. A structured log record is **data**:

```python
logger.info("login_failed", user_id=42, reason="bad_password")
# {"timestamp": "2026-...Z", "level": "INFO", "event": "login_failed",
#  "correlation_id": "...", "user_id": 42, "reason": "bad_password"}
```

```text
 request ──► stage A ──► stage B ──► stage C        (one correlation_id for all)
              │           │           │
              └───────────┴───────────┘
                          │
                 structured JSON records
        {timestamp, level, event, correlation_id, ...typed fields}
```

Every record is one JSON object with a fixed envelope (`timestamp`, `level`, `event`, `correlation_id`) plus typed fields. You can filter (`event == "login_failed"`), aggregate (`count by reason`), and alert on it — none of which free-text `print` survives. Two design rules keep logs usable:

- **Bounded cardinality:** `event` comes from a small, fixed vocabulary (`login_failed`, `payment_retried`). Never interpolate user IDs, URLs, or exception text *into the event name* — that explodes the number of distinct events and makes aggregation meaningless. Put variable data in **fields**, and keep high-cardinality values (like correlation IDs) out of metric labels entirely.
- **Never crash the program to log.** A field holding a `set`, `bytes`, an exception, or an arbitrary object must be converted to something JSON-safe (`_json_safe`) rather than raising.

### Correlation IDs & `contextvars`

One request fans out into many functions. Threading an ID through every signature is invasive and error-prone. A `ContextVar` solves it: set the ID once at the entry point, and every nested call reads it ambiently — while each `async` task / thread copy stays isolated:

```python
with correlation_scope(new_correlation_id()):
    handle_request()   # any depth: logger stamps the same correlation_id
```

Scopes must **restore the previous value** on exit (including nested scopes and exceptions), which is exactly what `ContextVar.reset(token)` does.

### Binary Search for the First Bad State

When badness is monotone — a prefix of good states followed by bad ones, as in "the first failing commit", "the first oversized payload", or a sorted version list — linear scanning wastes probes. Binary search (`find_first_bad`) finds the boundary in ⌈log₂ n⌉ predicate calls: probe the middle, keep the half that can contain the first bad element. This is the same idea as `git bisect`.

### Minimal Reproducers (ddmin-Style Minimization)

A 200-line failing input hides the bug; a 2-element one exposes it. Greedy 1-minimization repeatedly tries deleting one element at a time, keeping the deletion whenever the input *still fails*, until a full pass deletes nothing. The result is **1-minimal**: removing any single remaining element makes it pass. This is the one-element-at-a-time core of the *ddmin* algorithm (Zeller & Hildebrandt) used by delta-debugging tools. If the original input does not fail, return it unchanged — minimization is meaningless without a failing oracle (`fails`).

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 00-03
```

Open `work/00-03/safelog.py` and implement:

1. **Correlation context** — module-level `_correlation_id` `ContextVar` (default `None`); `get_correlation_id()`, `set_correlation_id(value) -> Token`, `correlation_scope(cid)` context manager that restores the previous value (nested scopes included), and `new_correlation_id()` returning a uuid4 hex string.
2. **`_json_safe(value)`** — recursively convert dicts (keys → `str`), lists/tuples, and sets to JSON-safe values; primitives pass through; exceptions become `"TypeName: message"`; everything else (including `bytes`) becomes `repr(value)`.
3. **`StructuredLogger(sink)`** — `debug/info/warning/error(event, **fields)` build a record `{timestamp (UTC ISO-8601), level, event, correlation_id, **fields}` with fields passed through `_json_safe`; raise `ValueError` for a non-string/empty `event` or a field shadowing a reserved key (including a duplicate `event=` field — take it via `*args` so Python's argument binding does not raise `TypeError` first); hand a **copy** of the record to `sink`.
4. **`format_record(record)`** — `json.dumps(record, sort_keys=True, default=str)`, always parseable in one line.
5. **`find_first_bad(items, is_bad)`** — binary search for the first `True` in a False\*True\* sequence; `None` if none; predicate exceptions propagate.
6. **`minimal_reproducer(items, fails)`** — greedy 1-minimization as described above; non-failing input returned unchanged (as a copy).

Run the automated test suite:

```bash
./learn test 00-03
```

---

## 4. Further Reading

- Python documentation: `logging` module and `contextvars` module (docs.python.org/3/library/)
- Andreas Zeller, *Why Programs Fail: A Guide to Systematic Debugging* (Morgan Kaufmann, 2009)
- Andreas Zeller & Ralf Hildebrandt, *Minimizing and Learning from Failure* (2002) — the ddmin paper
- Google, *Site Reliability Engineering* book, chapters on monitoring and troubleshooting (sre.google/books)
