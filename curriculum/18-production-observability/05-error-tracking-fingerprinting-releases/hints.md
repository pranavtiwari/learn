# Hints for 18-05: Error Tracking, Fingerprinting & Release Health

## Level 1 — Fingerprint the Shape, Not the Instance

Normalize volatile tokens in messages (hex addresses, UUIDs, long digit runs) to placeholders, reduce frames to `module.function@file_basename` (drop directories and line numbers), then hash type + message + frames. Same bug, different build, same fingerprint.

## Level 2 — Issues Are Mutable Aggregates

`IssueAggregator` keeps one `Issue` per fingerprint: count, first/last seen, releases, users. `resolve` records the resolving release; a later event for that fingerprint flips `resolved` off and sets `regression=True` (any later event when resolved without a release). Release health de-duplicates sessions by id before computing crash-free rates.

### Validation checklist

- Frame with empty function or negative/bool line: `ValueError`
- `resolve`/`get` unknown fingerprint: `KeyError`
- `is_spike` empty baseline or negative counts: `ValueError`

## Level 3 — Core Logic

```python
def normalize_message(msg):
    out = re.sub(r"0x[0-9a-fA-F]+", "<addr>", msg)
    out = re.sub(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b", "<uuid>", out)
    return re.sub(r"\b\d{6,}\b", "<num>", out)

def fingerprint(event):
    parts = [event.exception_type, normalize_message(event.message)]
    parts += [normalize_frame(f) for f in event.frames[:5]]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]
```

Pitfall: use `statistics.median` for spike baselines — means are dragged up by the spike itself, masking the very outlier you are hunting.
