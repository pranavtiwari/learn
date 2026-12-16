# Lesson 18-04: Structured Logging & Log Pipelines (Grafana Loki, ELK & New Relic Logs)

**Track:** `18-production-observability` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 60 min
**Prerequisite:** 00-03, 18-01

> Reference: Grafana Loki documentation (label-indexed streams, LogQL); ELK structured logging; New Relic Logs in context.

---

## 1. Why This Matters

Plain-text logs are unsearchable at scale and leak secrets into storage forever. Production pipelines emit **structured JSON** with a level, message, logger, timestamp, and — critically — the `trace_id` so a log line correlates with the distributed trace from 18-03.

Grafana Loki's insight is economic: index only low-cardinality **stream labels** (`app`, `level`, `env`) and compress everything else into chunks, instead of building a full inverted index over every word like Elasticsearch. Cardinality is therefore a correctness property, not just tuning.

---

## 2. Core Mental Model

```text
entry = {timestamp, level, message, logger, labels{app, env}, trace_id?, fields{...}}
  | redact on ingest (keys + text patterns) -> store
  | query: labels (exact, all must match) AND level >= min_level
           AND trace_id == ... AND regex search(message) AND substring(message)
  | count_over_time(start, end): entries with start <= timestamp < end, /duration for rate
```

### 2.1 Redaction (before anything leaves the service)

- **By key:** any key containing (case-insensitive) `password`, `secret`, `token`, `api_key`, `apikey`, `authorization`, or `credit_card` has its whole value replaced with `***REDACTED***`, recursively through nested dicts/lists.
- **By text pattern** (inside messages and string field values): emails → `[EMAIL]`, `Bearer <token>` → `Bearer ***REDACTED***`, `password=...`/`api_key=...` assignments → `key=***REDACTED***`, AWS keys `AKIA[0-9A-Z]{16}` → `***REDACTED***`, card-like digit runs (13–19 digits, optional separators) → `***REDACTED***`.

Redaction is idempotent and applied at ingest, so stored entries never contain the original secret.

### 2.2 Query semantics

`LogCollector.query(labels=None, min_level=None, trace_id=None, regex=None, contains=None)` returns matching entries (deep copies) in ingestion order. All supplied filters must match (AND). An invalid regex raises `ValueError`. `count_over_time` / `rate` apply the same label/level/trace filters in the half-open window `[start, end)`.

### Failure Modes & Edge Cases

- Levels are exactly `DEBUG < INFO < WARN < ERROR`; anything else raises `ValueError`.
- Label keys must match `[a-zA-Z_][a-zA-Z0-9_]*` with string values; `add_line` requires a JSON object with valid `level` and string `message`.
- Callers cannot mutate stored state: `entries` and `query` results are deep copies, and inputs are copied on ingest.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 18-04
```

Open `work/18-04/logpipeline.py` and implement (stdlib only):

1. **Redaction:** `redact_text(text) -> str`, `redact_value(key, value)` (deep-copies and redacts), `REDACTED = "***REDACTED***"`, `LEVELS` ordering dict.
2. **Entries:** `make_log(level, message, logger="app", timestamp=0.0, trace_id=None, labels=None, fields=None) -> dict` (redacted, validated), `serialize(entry) -> str` (sorted-key JSON), `parse_log_line(line) -> dict`.
3. **Collector:** `LogCollector` with `add(entry)`, `add_line(line)`, `entries` property, `query(...)`, `count_over_time(start, end, labels=None, min_level=None, trace_id=None)`, `rate(...)` (count / duration).

Run the automated test suite:

```bash
./learn test 18-04
```

---

## 4. Further Reading

- Grafana Loki Documentation, *Architecture* (label index + chunk store) and *LogQL*.
- Elasticsearch Documentation, *ECS field naming* for structured log schemas.
- OWASP Logging Cheat Sheet — secrets/PII handling at the logging boundary.
