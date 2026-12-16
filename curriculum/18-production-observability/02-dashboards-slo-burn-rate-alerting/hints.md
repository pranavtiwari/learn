# Hints for 18-02: Dashboards & Multi-Window SLO Burn-Rate Alerting

## Level 1 — Burn Rate Is a Ratio to the Budget

`burn_rate = error_ratio / (1 - slo_target)`. A 99.9% SLO has budget `0.001`, so a `0.0144` error ratio burns at `14.4x`. The multi-window trick is conjunction: fire only when the long window *and* the short window both exceed the threshold — the long window stops flapping blips, the short window stops stale hours-old evidence from paging.

## Level 2 — Manager State Is Keyed, Timed, and Pruned

`AlertManager` keeps, per `(name, grouping_key)`: last emitted timestamp, attempt timestamps, and per-group last page timestamp. On each `notify`, prune attempts older than `at - flap_window_s`, then apply in order: inhibition (page suppresses ticket), duplicate window, flap count. Record the attempt *before* deciding so flapping is detected from attempts, not just emissions.

### Validation checklist

- `slo_target` outside `(0, 1)`, ratio outside `[0, 1]`: `ValueError`
- Unknown rule name in `windows` mapping: ignored (only known rules fire)
- `flap_threshold < 1` or negative windows: `ValueError`

## Level 3 — Core Logic

```python
def burn_rate(error_ratio, slo_target):
    _check_ratio(error_ratio); _check_slo(slo_target)
    return error_ratio / (1.0 - slo_target)

def evaluate_windows(windows, slo_target, timestamp=0.0, rules=DEFAULT_BURN_WINDOWS):
    alerts = []
    for rule in rules:
        pair = windows.get(rule.name)
        if not pair:
            continue
        if burn_rate(pair["long"], slo_target) >= rule.threshold and \
           burn_rate(pair["short"], slo_target) >= rule.threshold:
            alerts.append(Alert(rule.name, rule.severity, ..., timestamp, rule.name))
    return sorted(alerts, key=lambda a: (0 if a.severity == "page" else 1, a.name))
```

Pitfall: sort severity with an explicit key — alphabetical order would put `"page"` before `"ticket"` only by luck.
