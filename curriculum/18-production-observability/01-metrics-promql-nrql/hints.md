# Hints for 18-01: Metrics, Histograms & PromQL / NRQL Queries

## Level 1 — Series Are (Name, Labels) Keys

Keep three dicts keyed by `(name, tuple(sorted(labels.items())))`: counters hold floats, gauges hold floats, histograms hold bucket counts plus sum/count. Validate names with a regex, reject `bool` numbers (`isinstance(True, int)` is `True`), and check the cardinality limit *only* when inserting a brand-new key.

## Level 2 — Reset-Aware Rates and Bucket Interpolation

For `counter_rate`, walk sorted in-window samples: add `curr - prev` when `curr >= prev`, else add `curr` (the reset case). For `histogram_quantile`, walk cumulative counts until reaching `q * total`, then interpolate: `lower + (upper - lower) * (rank - prev_cum) / in_bucket`. If the matching bucket is the implicit `+Inf` bucket, return the last finite bound instead.

### Validation checklist

- Counter amount `< 0`, NaN, or infinite: `ValueError`
- Bad metric/label name or non-string label value: `ValueError`
- New series beyond `max_series`: `CardinalityError`

## Level 3 — Core Loops

```python
increase = 0.0
for (_, prev), (_, curr) in zip(samples, samples[1:]):
    increase += (curr - prev) if curr >= prev else curr
rate = increase / (samples[-1][0] - samples[0][0]) if len(samples) > 1 else 0.0
```

Pitfall: histogram exposition uses *cumulative* counts per bucket and emits `le="+Inf"` last; sort exposition lines by `(name, label-string)` so output is deterministic.
