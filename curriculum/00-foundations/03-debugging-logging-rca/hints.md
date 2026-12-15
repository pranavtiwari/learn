# Hints for 00-03: Debugging, Logging & Root-Cause Analysis

## Level 1 — Correlation Context & JSON Safety

- `set_correlation_id` is one line: return `_correlation_id.set(value)`. The returned `Token` is what later restores the old value — `correlation_scope` sets the new ID, yields, and resets that token in a `finally` block, which is why nested scopes and exceptions restore correctly.
- In `_json_safe`, check the easy cases first (primitives pass through), then `Exception` (`f"{type(value).__name__}: {value}"`), then containers. Dict keys must become `str(k)`; tuples become lists just like lists. For anything left over — `bytes`, arbitrary objects — `repr(value)` is always a safe string.
- Hint: `bool` is a subclass of `int`, but both pass through as primitives, so a single `isinstance` tuple covers them.

## Level 2 — The Structured Logger

- Build the envelope first, then merge fields: `{"timestamp": ..., "level": ..., "event": ..., "correlation_id": get_correlation_id()}`. Timestamp: `datetime.now(timezone.utc).isoformat()`.
- Validate before building anything: `event` must be a non-empty `str`, and no field key may be in `{"timestamp", "level", "event", "correlation_id"}` — both violations raise `ValueError` and `sink` must not be called.
- Convert each field value with `_json_safe`, then call `self.sink(dict(record))` — a copy, so later mutation of the handed-out dict cannot corrupt the logger's record.
- `format_record` is a single `json.dumps(record, sort_keys=True, default=str)`; the `default=str` is the last-resort safety net for values that never went through a logger.
- Subtlety: the level methods take the event via `*args` (`logger.info("ok", event="shadow")` must raise `ValueError`, not Python's binding `TypeError`). A named `event` parameter would swallow that duplicate before your code runs; with `*args`, a duplicate `event=` lands in `fields` where the reserved-key check rejects it, while `logger.info(event="x")` (keyword only) still works.

## Level 3 — Binary Search & 1-Minimization

- `find_first_bad` is lower-bound search: keep `lo`/`hi` with `[0, lo)` known good and `hi` as the sentinel "end / first known bad". While `lo < hi`, probe `mid = (lo + hi) // 2`; bad → `hi = mid`, good → `lo = mid + 1`. At the end, `lo` is the first bad index, or `len(items)` (→ return `None`) when nothing is bad. No extra probe after the loop.
- `minimal_reproducer`: first check `fails` on a copy of the input — if it does not fail, return the copy unchanged. Then loop passes over the current list; at each index try the list without that element. If the candidate still fails, keep it (and re-examine the same index, since the next element shifted down); otherwise move on. Stop when a full pass removes nothing — that fixpoint is exactly 1-minimality.
- Sanity check your minimizer: for `fails = lambda xs: 3 in xs and 7 in xs` on `[1, 2, 3, 4, 5, 7, 8, 9]`, every noise element is removable and `3`/`7` never are, so the answer must be `[3, 7]`.
