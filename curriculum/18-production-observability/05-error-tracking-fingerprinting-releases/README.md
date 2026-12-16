# Lesson 18-05: Error Tracking, Stack Fingerprinting & Release Health (Sentry & Datadog)

**Track:** `18-production-observability` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 60 min
**Prerequisite:** 18-04

> Reference: Sentry issue grouping documentation (stack-trace fingerprinting, normalization); Datadog Error Tracking release health.

---

## 1. Why This Matters

A crash loop generates thousands of events that are really *one* bug. Error trackers group them into **issues** by fingerprinting the normalized stack trace — Sentry discards volatile data (memory addresses, long IDs, UUIDs) and line numbers so the same bug from different builds groups together, while genuinely different call sites stay separate.

Two lifecycle questions follow: did a **resolved** issue come back in a new release (**regression**), and is this release actually healthier (**crash-free users/sessions**)? Shipping a release gate on raw event counts, without crash-free rates, waves through builds that crash fewer users, less often — exactly backwards.

---

## 2. Core Mental Model

```text
Frame(function, module, file, line)
  normalize_frame -> "module.function@basename"     (line + dirs dropped!)
  normalize_message: 0xaddr / UUID / 6+ digit runs -> <volatile> placeholders
  fingerprint = sha256(type + normalized message + top frames)[:16]

Issue: count, first/last seen, releases, users, resolved?, regression?
resolve(fp, release) --new event--> regression=True, resolved=False
```

### 2.1 Fingerprinting

`fingerprint(event)` hashes the exception type, normalized message, and the normalized frames (max 5, innermost first as given). Two events differing only in addresses, IDs, file paths' directories, or line numbers fingerprint identically. Different exception types, messages, or frame functions do not.

### 2.2 Release health

`release_health(sessions)` groups `SessionRecord` by release, de-duplicating by `(release, session_id)` (a session counts crashed if *any* record for it crashed). `crash_free_rate = 1 - crashed_sessions / total_sessions`; `crash_free_user_rate` uses distinct users with no crashed session. Results sort by release name.

### 2.3 Spike detection

`is_spike(recent_count, baseline_counts)` compares against the median baseline bucket: spike iff `recent >= 3 * median` **and** `recent - median >= 10`. An all-zero baseline therefore spikes at `recent >= 10`. `detect_spike_buckets(counts)` applies the same rule per bucket against the median of all *other* buckets.

### Failure Modes & Edge Cases

- Frames require non-empty `function`; line must be `int >= 0` (bool rejected). Events require non-empty exception type and message; timestamps finite.
- `IssueAggregator.resolve` on an unknown fingerprint raises `KeyError`.
- Empty sessions → `[]`; empty baseline in `is_spike` raises `ValueError`; negative counts raise.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 18-05
```

Open `work/18-05/errortracking.py` and implement (stdlib only):

1. **Normalization:** `Frame`, `normalize_frame(frame) -> str`, `normalize_message(message) -> str`, `stack_fingerprint(frames) -> str`, `ErrorEvent`, `fingerprint(event) -> str`.
2. **Aggregation:** `Issue` dataclass and `IssueAggregator` with `add(event) -> Issue`, `get(fp) -> Issue` (`KeyError` if absent), `resolve(fp, release=None) -> Issue`, `issues() -> list[Issue]` sorted by `(-count, fingerprint)`.
3. **Release health & spikes:** `SessionRecord`, `ReleaseHealth`, `release_health(sessions)`, `is_spike(recent, baseline)`, `detect_spike_buckets(counts) -> list[str]` sorted.

Run the automated test suite:

```bash
./learn test 18-05
```

---

## 4. Further Reading

- Sentry Documentation, *Issue Grouping* (fingerprinting, normalization, stack-trace rules).
- Datadog Documentation, *Error Tracking* and release health / crash-free rates.
- Google SRE Workbook, *Release canaries* — crash-free gating before promotion.
