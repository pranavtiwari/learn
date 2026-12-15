# Hints for 00-05: Back-of-the-Envelope Estimation

## Level 1 — Units First, Formulas Second

Every bug in this lesson is a unit bug. Pin these down before coding:

- Latencies enter Little's Law in **seconds**, but `JEFF_DEAN_LATENCY_NS`
  is in nanoseconds — convert (`ns / 1e9`) at the call site, not in the dict.
- A day is `86400` seconds, so `avg_qps = users * req_per_day / 86400`.
- Bandwidth is in **bits**, payloads in **bytes**: multiply/divide by 8.
- Utilization `rho` is a fraction in `[0, 1)`, never a percent.

Think in orders of magnitude: if `lambda * W` is ~100, you need ~100
concurrent workers; being off by 20% does not matter, being off by 10x does.

## Level 2 — Each Formula and Its Validation

- Little's Law: `L = lambda * W`, `W = L / lambda` (raise `ValueError` if
  `lambda <= 0` for the latency form), concurrency is the same product.
- Peak: `peak_qps = avg_qps * peak_factor`; reject non-positive users/rate
  and `peak_factor < 1` — a "peak" below average is a modelling error.
- M/M/1: `response = service / (1 - rho)`; `rho >= 1` means the queue grows
  without bound, so raise instead of returning infinity/negative time.
- Storage: multiply record size x records/day x retention days x replicas x
  overhead, then `math.ceil(...)` to an `int`; reject non-positives and
  `replicas < 1`.
- Egress/max-QPS are inverses: `qps = link_bps / (bytes * 8)`. Check with
  `max_qps * bytes * 8 == link`.
- Fsync budget: `writes = device_fsyncs / fsyncs_per_write` (group commit
  lowers `fsyncs_per_write`); `iops = writes * write_amplification`.

## Level 3 — fmt_bytes and capacity_report Glue

`fmt_bytes`: below 1024 print integer bytes (`"500 B"`). Otherwise divide by
1024 repeatedly through `KiB, MiB, GiB, TiB`, format with `f"{v:.2f}"`, then
strip trailing zeros and a trailing dot (`"1.50" -> "1.5"`, `"1.00" -> "1"`):

```python
def fmt_bytes(n):
    if n < 1024:
        return f"{int(n)} B"
    value, idx = float(n), -1
    units = ["KiB", "MiB", "GiB", "TiB"]
    while value >= 1024 and idx < len(units) - 1:
        value /= 1024
        idx += 1
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return f"{text} {units[idx]}"
```

Watch the rounding spill: `1023.999 KiB` formats to `"1024.00"` — promote to
the next unit so you print `1 MiB`, not `1024 KiB`.

`capacity_report` is pure composition — call your own helpers in order
(avg -> peak -> concurrency at peak -> egress at peak -> storage ->
`fmt_bytes(storage)`) and let their `ValueError`s propagate. No new math.
