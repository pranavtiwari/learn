# Lesson 00-05: Back-of-the-Envelope Estimation — Jeff Dean's Numbers

**Track:** `00-foundations` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 60 min
**Prerequisite:** 00-04

> Reference: [`../../../guides/latency-numbers.md`](../../../guides/latency-numbers.md) — this repo's latency/throughput reference card.

---

## 1. Why This Matters

Most bad architectures are not slow algorithms — they are designs never checked against physics. A cross-continent RPC per item, a `fsync` per write, or a cache sized for average rather than peak load saturates long before code gets clever. Jeff Dean's order-of-magnitude latencies for caches, memory, SSDs, disks, and networks rule designs in or out on a whiteboard in 30 seconds.

This lesson turns those intuitions into a calculator: Little's Law for concurrency, peak-to-average QPS, M/M/1 blow-up near saturation, and storage/egress/IOPS budgets. The goal is being within a factor of two before you write code, so bottlenecks are predicted, not discovered in production.

---

## 2. Core Mental Model

### 2.1 Jeff Dean's latency numbers (nanoseconds, order-of-magnitude)

```text
l1_cache                1 ns        1   (CPU cycle)
l2_cache                4 ns        4
main_memory           100 ns        100
ssd_random_read    100,000 ns        100 us   (NVMe random read)
same_datacenter_rtt 500,000 ns      500 us
disk_seek        10,000,000 ns      10 ms    (HDD seek + rotation)
cross_continent_rtt 150,000,000 ns  150 ms
```

Each step is roughly 10x–1000x slower. Three questions decide most designs: *how many* hops are on the critical path, *how many items* each request touches (100x fan-out over RAM already costs 10 us), and *where the queue forms* near capacity.

### 2.2 Little's Law: concurrency = arrival rate x latency

For any stable system, mean items in system `L = lambda * W` (`lambda` = arrivals/sec, `W` = mean time in system, seconds); rearranged, `W = L / lambda`. Serving `lambda` at latency `W` needs at least `lambda * W` concurrent workers — no threading trick beats it:

```text
        lambda (req/s)                 W (sec in system)
 clients ----------> [  server pool  ] ----------> done
                      L = lambda * W items inside on average
  e.g. 2000 req/s x 0.05 s = 100 concurrent requests => >=100 workers
```

### 2.3 Peak-to-average, queueing, and saturation

```text
avg_qps  = total_users * requests_per_user_per_day / 86400
peak_qps = avg_qps * peak_factor          (peak_factor >= 1, often 3-5x)
```

Size for peak, not average. Near saturation an M/M/1 queue blows up: mean response `= service_time / (1 - rho)` for utilization `rho < 1`, so `rho = 0.9` means 10x service time and `rho = 0.5` means 2x. Running hot is a latency cliff.

### 2.4 Storage, egress, and IOPS budgets

```text
storage_bytes = ceil(record_bytes * records_per_day * retention_days
                     * replicas * overhead_factor)
egress_bps    = qps * response_bytes * 8
max_qps       = link_bps / (response_bytes * 8)   (exact inverse)
writes/sec    = device_fsyncs_per_sec / fsyncs_per_write
IOPS needed   = writes/sec * write_amplification
```

Examples: 1M users x 10 req/day is ~116 QPS average (~350 at 3x peak) — one modest server; at 1 KB responses that is ~2.8 Mbps peak egress. A 200 fsync/sec device caps at 200 writes/sec (one fsync/write) or 2,000 with group commit (10 writes/fsync); LSM write amplification 10x then demands 20,000 IOPS. `fmt_bytes` renders sizes deterministically (`1536 -> "1.5 KiB"`, `500 -> "500 B"`).

Edge cases: validate positives, `peak_factor >= 1`, `0 <= rho < 1`, `replicas >= 1`; storage rounds **up** (ceil) so budgets never understate.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 00-05
```

Open `work/00-05/estimator.py` and implement (stdlib only, Python 3.9+):

1. `JEFF_DEAN_LATENCY_NS` — the dict in §2.1.
2. `little_law_length`, `little_law_latency`, `required_concurrency` — §2.2.
3. `avg_qps`, `peak_qps` — §2.3 math; `ValueError` unless inputs `> 0` and `peak_factor >= 1`.
4. `mm1_mean_response_sec` — §2.3; `ValueError` unless `service > 0` and `0 <= rho < 1`.
5. `storage_bytes` — §2.4 ceil formula; positives, `replicas >= 1`.
6. `egress_bits_per_sec`, `max_qps_for_bandwidth` — §2.4 inverse pair.
7. `writes_per_sec_for_fsyncs`, `iops_needed` — §2.4 fsync/IOPS budgets.
8. `fmt_bytes(n)` — largest unit with value `>= 1`, 2-decimal trimmed (`1 KiB`, `1.5 KiB`).
9. `capacity_report(users, requests_per_user_per_day, peak_factor, response_bytes, mean_latency_sec, record_bytes, records_per_day, retention_days, replicas=1)` — dict with keys `avg_qps`, `peak_qps`, `required_concurrency_at_peak`, `egress_bits_per_sec_at_peak`, `storage_bytes`, `storage_human`.

All `ValueError` conditions above must raise (no silent clamping).

Run the test suite:

```bash
./learn test 00-05
```

---

## 4. Further Reading

- [`../../../guides/latency-numbers.md`](../../../guides/latency-numbers.md) — this repo's Jeff Dean latency/throughput reference card and cheat sheet.
- Jeffrey Dean & Luiz André Barroso, "The Tail at Scale," *Communications of the ACM* (2013) — how tail latencies and queued fan-out dominate real systems.
- Jeff Dean's talks on systems techniques and large-scale storage (Google/ACM lecture series) and the "Numbers Everyone Should Know" tradition from his Stanford/Systems lectures — latency numbers as design constraints.
- John D. C. Little, "A Proof for the Queuing Formula: L = λW," *Operations Research* (1961) — the original Little's Law proof.
- Martin Kleppmann, *Designing Data-Intensive Applications* (O'Reilly, 2017), Chapters 1–2 — back-of-the-envelope capacity estimation in practice.
