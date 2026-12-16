# Lesson 00-05: Back-of-the-Envelope Estimation — Jeff Dean's Numbers

**Track:** `00-foundations` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 60 min
**Prerequisite:** 00-04

> Reference: [`../../../guides/latency-numbers.md`](../../../guides/latency-numbers.md) — this repo's latency/throughput reference card.

---

## 1. Why This Matters

Most bad architectures do not fail because someone chose a slow sorting algorithm; they fail because nobody checked the design against hardware physics. Issuing 50 sequential cross-region RPCs on a request path, calling `fsync()` per individual row on spinning disk, or sizing caches and network links for 24-hour averages instead of peak bursts guarantees saturation long before code optimization helps.

Jeff Dean's order-of-magnitude latencies turn hardware physics into 30-second whiteboard sanity checks. Knowing that main memory is ~100× slower than L1 cache, an NVMe random read is ~1,000× slower than RAM, and a cross-continent round-trip is ~1,500× slower than an NVMe read lets you rule out impossible designs before writing code.

This lesson turns those heuristics into a strict Python calculator: Little's Law for concurrency, peak-to-average QPS, M/M/1 queueing cliffs near saturation, egress bandwidth, fsync/IOPS budgets, and deterministic IEC byte formatting. Being within a factor of two *before* building predicts bottlenecks instead of discovering them during an outage.

---

## 2. Core Mental Model

### 2.1 Jeff Dean's Latency Hierarchy

| Constant Key | Latency (ns) | Human Scale | Relative to L1 | Architectural Implication |
|---|---:|---:|---:|---|
| `l1_cache` | `1` | 1 ns | 1× | Fits in core; sequential array loops live here |
| `l2_cache` | `4` | 4 ns | 4× | Per-core cache; small hot working sets |
| `main_memory` | `100` | 100 ns | 100× | Pointer chasing stalls CPU pipelines |
| `ssd_random_read` | `100,000` | 100 µs | 100,000× | ~10,000 random reads/sec per queue |
| `same_datacenter_rtt` | `500,000` | 500 µs | 500,000× | Budget ~20 serial RPCs inside a 10 ms SLO |
| `disk_seek` | `10,000,000` | 10 ms | 10,000,000× | ~100 HDD seeks/sec; write sequentially |
| `cross_continent_rtt` | `150,000,000` | 150 ms | 150,000,000× | Speed of light in fiber; avoid chatty hops |

Three questions decide most designs: **how many** network/disk hops sit on the critical path, **how many items** each request fans out over, and **which resource** saturates first.

### 2.2 Little's Law & Concurrency Sizing

For any stable system, mean items in the system $L$ equals arrival rate $\lambda$ (req/s) times mean time in system $W$ (seconds):

$$L = \lambda \cdot W \qquad \Longleftrightarrow \qquad W = \frac{L}{\lambda}$$

```text
         lambda (req/s)                 W (mean latency in sec)
  clients ───────────► [   service / pool   ] ───────────► responses
                         L = lambda * W active requests
```

**Worked trace:** Serving $\lambda = 2{,}000\text{ req/s}$ at $W = 0.05\text{ s}$ (50 ms) requires $L = 2{,}000 \times 0.05 = 100$ concurrent workers—no scheduling trick beats physics. If a downstream dependency slows 10× to $0.50\text{ s}$, in-flight concurrency jumps to $1{,}000$, exhausting a 200-worker pool immediately.

### 2.3 Peak-to-Average Load & M/M/1 Saturation Cliffs

Traffic concentrates into diurnal peaks rather than spreading evenly over 86,400 seconds/day:

```text
avg_qps  = total_users * requests_per_user_per_day / 86400
peak_qps = avg_qps * peak_factor        (peak_factor >= 1, often 2x–5x)
```

Size for peak, and never run near 100% utilization ($\rho \to 1$). In an M/M/1 queue with service time $S$ and utilization $\rho \in [0, 1)$, mean response time explodes nonlinearly:

$$R = \frac{S}{1 - \rho}$$

| Utilization ($\rho$) | Multiplier | Mean Response ($S = 10\text{ ms}$) |
|---:|---:|---:|
| `0.00` | 1.0× | 10 ms |
| `0.50` | 2.0× | 20 ms |
| `0.80` | 5.0× | 50 ms |
| `0.90` | 10.0× | 100 ms |
| `0.95` | 20.0× | 200 ms |

At $\rho = 0.9$, latency is already 10× service time; production autoscalers therefore target $\rho \le 0.5\text{--}0.7$.

### 2.4 Storage, Egress & Fsync/IOPS Budgets

```text
storage_bytes = ceil(record_bytes * records_per_day * retention_days * replicas * overhead_factor)
egress_bps    = qps * response_bytes * 8
max_qps       = link_bps / (response_bytes * 8)
writes/sec    = device_fsyncs_per_sec / fsyncs_per_write
IOPS needed   = writes/sec * write_amplification
```

**Worked example:** 86,400 users × 1 req/day = `1.0` avg QPS (`3.0` at `peak_factor=3.0`). At `mean_latency_sec = 0.1`, peak concurrency is `0.3`. With 1,000 B responses, peak egress is `3.0 * 1000 * 8 = 24,000 bps`. Storing 1,000 100-byte records/day for 30 days with 3 replicas uses `9,000,000` bytes (`8.58 MiB`). A 200 fsync/s disk yields 200 writes/s at `fsyncs_per_write=1`, or 2,000 writes/s with group commit (`0.1`); 10× LSM write amplification then demands 20,000 physical IOPS. `fmt_bytes` formats binary IEC units (`B`, `KiB`, `MiB`, `GiB`, `TiB`, `PiB`) to ≤2 decimals with trailing zeros trimmed (`1536 -> "1.5 KiB"`).

### Failure Modes & Edge Cases

- **No silent clamping:** Invalid inputs (`utilization >= 1` or `< 0`, `peak_factor < 1`, `replicas < 1`, negative `fmt_bytes`, or zero/negative rates/sizes where division occurs) must raise `ValueError`.
- **Bit vs. byte 8× errors:** Comparing `MB/s` directly to `Gbps` off-by-8 mispredicts link saturation.
- **Zero-rate boundaries:** `little_law_length(0, 5.0)`, `egress_bits_per_sec(0, 1024)`, and `iops_needed(0, 5)` return `0.0`, while zero denominators (`arrival_rate <= 0` in `little_law_latency`, `response_bytes <= 0` in `max_qps_for_bandwidth`) raise `ValueError`.
- **Ceiling rounding:** `storage_bytes` returns an `int` via `math.ceil` so fractional estimates never under-provision.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 00-05
```

Open `work/00-05/estimator.py` and implement in Python 3.9+ stdlib:

1. `JEFF_DEAN_LATENCY_NS` — dict of the 7 latency constants in §2.1.
2. `little_law_length`, `little_law_latency`, `required_concurrency` — §2.2 formulas with validation.
3. `avg_qps`, `peak_qps` — positive inputs, `peak_factor >= 1`.
4. `mm1_mean_response_sec` — `service_time_sec > 0`, `0 <= utilization < 1`.
5. `storage_bytes` — `math.ceil` integer total; positive inputs, `replicas >= 1`.
6. `egress_bits_per_sec`, `max_qps_for_bandwidth` — §2.4 inverse pair.
7. `writes_per_sec_for_fsyncs`, `iops_needed` — §2.4 durability/IOPS budgets.
8. `fmt_bytes(n)` — deterministic IEC binary formatting (`0 -> "0 B"`, `1536 -> "1.5 KiB"`).
9. `capacity_report(users, requests_per_user_per_day, peak_factor, response_bytes, mean_latency_sec, record_bytes, records_per_day, retention_days, replicas=1)` — dict with keys `avg_qps`, `peak_qps`, `required_concurrency_at_peak`, `egress_bits_per_sec_at_peak`, `storage_bytes`, `storage_human`.

Run the test suite:

```bash
./learn test 00-05
```

---

## 4. Further Reading

- [`../../../guides/latency-numbers.md`](../../../guides/latency-numbers.md) — this repo's Jeff Dean latency/throughput reference card.
- [`../../../papers/the-tail-at-scale.md`](../../../papers/the-tail-at-scale.md) — Dean & Barroso on tail amplification and queueing.
- [`../../../papers/lsm-tree.md`](../../../papers/lsm-tree.md) — compaction write amplification and IOPS budgets.
- John D. C. Little, "A Proof for the Queuing Formula: $L = \lambda W$" (*Operations Research*, 1961).
- Martin Kleppmann, *Designing Data-Intensive Applications* (O'Reilly, 2017), Chapters 1–2.
