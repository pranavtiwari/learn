# Production Observability & APM Stack Guide

Modern production debugging spans **metrics, logs, traces, continuous profiles, error tracking, and feature flags**. Tools change names, but the underlying data models and query patterns are universal.

> **Paired Curriculum Track:** [Track 18 — Production Observability, APM & Ops Tooling](../tracks/18-production-observability.md)

---

## 1. The Observability Pillars & Tool Equivalence

| Signal / Capability | Core Data Model | Open-Source / CNCF Stack | Commercial APM / SaaS Equivalents |
|---|---|---|---|
| **Metrics & Dashboards** | Time-series `(metric, labels) -> (timestamp, float64)` | **Prometheus** + **Grafana** (or VictoriaMetrics / Mimir) | **New Relic Metrics**, **Datadog Metrics**, CloudWatch |
| **Distributed Tracing (APM)** | Parent-child span DAGs linked by `trace_id` (`W3C traceparent`) | **OpenTelemetry** + **Grafana Tempo** / **Jaeger** | **New Relic APM**, **Datadog APM**, **Honeycomb** |
| **Structured Logs** | Timestamped JSON records + low-cardinality stream labels | **Grafana Loki** + Fluent Bit / Vector, **ELK / OpenSearch** | **New Relic Logs**, **Datadog Logs**, Splunk |
| **Continuous Profiling** | Periodic call-stack + allocation samples (pprof / eBPF) | **Grafana Pyroscope**, **Parca** | **New Relic / Datadog Continuous Profiler** |
| **Error Tracking** | Normalized stack-trace fingerprints + release health | **GlitchTip** / self-hosted **Sentry** | **Sentry**, **Rollbar**, **Bugsnag** |
| **Alerting & On-Call** | Multi-window SLO burn-rate rules + grouping/silencing | **Prometheus Alertmanager** + Grafana Alerting | **PagerDuty**, Opsgenie, New Relic Alerts |
| **Feature Flags** | Deterministic hash-bucketed targeting + kill switches | **Flagsmith**, **Unleash**, OpenFeature | **LaunchDarkly**, **Statsig** |

---

## 2. PromQL ↔ NRQL Quick Cheat Sheet

Suppose your service exposes HTTP request counters and latency histograms (`http_requests_total`, `http_request_duration_seconds_bucket` in Prometheus; `Transaction` events in New Relic):

| Question | PromQL (Prometheus / Grafana) | NRQL (New Relic) |
|---|---|---|
| **Request Rate (RPS)** | `sum by (service) (rate(http_requests_total[5m]))` | `SELECT rate(count(*), 1 second) FROM Transaction FACET appName SINCE 5 minutes ago` |
| **5xx Error Rate (%)** | `100 * sum(rate(http_requests_total{status=~"5.."}[5m])) / sum(rate(http_requests_total[5m]))` | `SELECT percentage(count(*), WHERE httpResponseCode >= 500) FROM Transaction SINCE 5 minutes ago` |
| **p99 Latency** | `histogram_quantile(0.99, sum by (le, route) (rate(http_request_duration_seconds_bucket[5m])))` | `SELECT percentile(duration, 99) FROM Transaction FACET name SINCE 5 minutes ago` |
| **Top 5 Slowest Endpoints** | `topk(5, histogram_quantile(0.95, sum by (le, route) (rate(http_request_duration_seconds_bucket[5m]))))` | `SELECT percentile(duration, 95) FROM Transaction FACET name ORDER BY percentile(duration, 95) DESC LIMIT 5` |

---

## 3. RED vs. USE Dashboard Design

Never slap random gauges onto a dashboard. Organize every screen around a question:

- **RED Method (for Request-Driven Services / APIs):**
  - **R**ate: Requests per second (by route / status).
  - **E**rrors: Failed requests/sec and 5xx ratio.
  - **D**uration: Latency distributions (**p50, p95, p99**—never just averages!).
- **USE Method (for Resources: CPU, Memory, Disk, Network, DB Pools):**
  - **U**tilization: % of resource busy (e.g., 75% connection pool in use).
  - **S**aturation: Queue depth / wait time (e.g., runnable threads waiting for CPU, queued DB queries).
  - **E**rrors: Hardware/OS/pool timeout errors.

---

## 4. Two Production Traps That Break Teams

### Trap 1: High-Cardinality Metric Labels
Adding unbounded values (`user_id`, `email`, `request_id`, raw URL paths with IDs like `/orders/982341`) to Prometheus/Datadog metric labels creates **millions of distinct time series**, OOM-killing your TSDB and spiking billing.
- **Rule:** Keep metric labels **bounded** (`service`, `env`, `route_template`, `status_class`). Put high-cardinality IDs (`user_id`, `trace_id`) in **structured logs** and **trace span attributes**!

### Trap 2: Alerting on Symptoms Without Error Budgets (Alert Fatigue)
Paging on `"CPU > 80%"` or `"5xx count > 10"` wakes engineers up for harmless spikes while missing slow brownouts.
- **Rule:** Page **only** on actionable **multi-window SLO burn-rate** alerts (e.g., burning > 2% of your 30-day error budget in 1 hour *and* still burning over the last 5 minutes), and route slow burn to a daytime ticket.
