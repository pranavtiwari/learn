# Lesson 18-02: Grafana Dashboards (RED/USE) & Multi-Window SLO Burn-Rate Alerting

**Track:** `18-production-observability` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 18-01

> Reference: Google SRE Workbook, *Alerting on SLOs* (multi-window burn-rate alerts); Tyler Akidau / Brendan Gregg RED & USE methods.

---

## 1. Why This Matters

A dashboard with 40 panels nobody trusts is worse than none. The **RED** method (Rate, Errors, Duration) covers every request-driven service; **USE** (Utilization, Saturation, Errors) covers every resource. If a service dashboard cannot answer "is it fast, is it failing, and is a resource saturated?", it is decoration.

Alerting on raw error ratio pages at 3 a.m. for blips and misses slow leaks. Google's multi-window burn-rate alerts fix both: a fast window catches outages in minutes, a slow window catches budget leaks in hours, and requiring *both* windows to burn suppresses flapping noise.

---

## 2. Core Mental Model

```text
error budget rate = 1 - SLO target          (99.9% SLO -> budget 0.001)
burn rate         = observed error ratio / budget rate

   error ratio 0.004 on 99.9% SLO -> burn 4.0  (budget consumed 4x sustainable)

fast-burn rule: long 1h >= 14.4x AND short 5m >= 14.4x  -> page
slow-burn rule: long 6h >= 6x    AND short 30m >= 6x    -> ticket
```

### 2.1 Dashboard validation

`validate_dashboard(panels)` returns a deterministic list of issue strings (empty = valid). A `Panel(title, kind, signals)` has kind `"red"`, `"use"`, or `"custom"`. RED coverage needs signals containing `rate`, `error`, `duration` (case-insensitive substring); USE needs `utilization`, `saturation`, `error` across its panels. Duplicate titles, empty titles/signals, and unknown kinds are issues.

### 2.2 Multi-window evaluation

`evaluate_windows(windows, slo_target, timestamp)` takes `{rule_name: {"long": ratio, "short": ratio}}` and emits an `Alert` only when **both** windows' burn rates meet the rule threshold. Pages sort before tickets, then by name. Missing rule entries simply do not fire; ratios outside `[0, 1]` raise `ValueError`.

### 2.3 Grouping, inhibition, flap suppression

`AlertManager.notify(alert, timestamp)` returns the alert if emitted, else `None`:

- **Duplicate suppression:** same `(name, grouping_key)` re-notified within `group_window_s` of the last *emitted* alert is suppressed.
- **Inhibition:** a `page` alert inhibits `ticket` alerts with the same `grouping_key` for `group_window_s`.
- **Flap suppression:** once `flap_threshold` notify attempts for a key fall inside `flap_window_s`, further attempts are suppressed until attempts age out of that window.

### Failure Modes & Edge Cases

- Invalid SLO (`0` or `1` inclusive), ratios, thresholds, or negative windows raise `ValueError`.
- `red_metrics` with zero requests returns `0.0` rates (no division by zero); negative counts raise.
- Timestamps passed to `notify` may be any float but non-finite values raise.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 18-02
```

Open `work/18-02/alerting.py` and implement (stdlib only):

1. **Dashboard model:** `Panel`, `validate_dashboard`, `red_metrics(requests, errors, durations) -> REDMetrics(rate, error_ratio, avg_duration)`, `use_metrics(utilization, saturation, errors) -> USEMetrics`.
2. **Burn rates:** `BurnWindow`, `DEFAULT_BURN_WINDOWS`, `burn_rate(error_ratio, slo_target)`, `evaluate_windows(...) -> list[Alert]`.
3. **Alertmanager:** `AlertManager(group_window_s=300.0, flap_threshold=3, flap_window_s=600.0)` with `notify(alert, timestamp) -> Alert | None` and `group_alerts(alerts) -> dict[str, list[Alert]]` (grouping by `grouping_key`, falling back to name).

Run the automated test suite:

```bash
./learn test 18-02
```

---

## 4. Further Reading

- Google SRE Workbook, Chapter 5: *Alerting on SLOs* (multi-window, multi-burn-rate alerts).
- Grafana Documentation, *RED method* and *USE method* dashboard guides.
- Prometheus Documentation, *Alertmanager: grouping, inhibition, silences*.
