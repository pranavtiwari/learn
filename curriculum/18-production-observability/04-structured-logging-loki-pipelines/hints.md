# Hints for 18-04: Structured Logging & Log Pipelines

## Level 1 — Redact at Ingest, Index Only Labels

The collector stores deep-copied, redacted entries. Query filters mirror Loki: labels must match exactly (they are the stream identity), everything else is a post-filter over stored entries in ingestion order. trace_id correlation works because it is just another stored field compared exactly.

## Level 2 — Two Redaction Layers

Key-based redaction walks dicts/lists recursively and replaces whole values for sensitive key substrings. Text redaction applies regexes in a safe order: credential assignments and Bearer tokens first, then AWS keys, card-like digit runs, then emails — emails last so an address inside a `password=` value is already gone. Keep patterns compiled at module level.

### Validation checklist

- Unknown level (anywhere: make_log/add/query min_level): `ValueError`
- Bad label key or non-string label value: `ValueError`
- `add_line` with non-JSON or non-object JSON: `ValueError`; invalid query regex: `ValueError`
- `rate` with `end <= start`: `ValueError`

## Level 3 — Core Loops

```python
def redact_value(key, value):
    if key is not None and _SENSITIVE.search(str(key)):
        return REDACTED
    if isinstance(value, dict):
        return {k: redact_value(k, v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(None, v) for v in value]
    if isinstance(value, str):
        return redact_text(value)
    return value
```

Pitfall: return deep copies from `entries`/`query` (`copy.deepcopy`) — otherwise a caller mutating a result corrupts the store and can smuggle unredacted data back in.
