# Jeff Dean's Latency & Throughput Reference Card (Modern Edition)

Knowing hardware orders of magnitude lets you rule out bad architectures in 30 seconds on a whiteboard—before writing a single line of code.

---

## 1. Latency Numbers Every Engineer Should Know

| Operation | Typical Latency | Human Scale (`1 ns = 1 sec`) |
|---|---|---|
| L1 cache reference | `~0.5–1 ns` | 1 second |
| Branch mispredict | `~5 ns` | 5 seconds |
| L2 cache reference | `~4–7 ns` | 7 seconds |
| Mutex lock / unlock (uncontended) | `~15–25 ns` | 20 seconds |
| Main memory (DDR5) reference | `~80–100 ns` | 1.5 minutes |
| Compress 1 KB with LZ4 / Snappy | `~2–3 µs` | 45 minutes |
| Send 2 KB over 100 Gbps NIC (datacenter) | `~10–20 µs` | 4 hours |
| NVMe SSD 4 KB random read | `~50–100 µs` | 1 day |
| Round-trip within same datacenter (RPC) | `~200–500 µs` | 5 days |
| Read 1 MB sequentially from DDR5 | `~20–40 µs` | 1 hour |
| Read 1 MB sequentially from NVMe SSD | `~200–500 µs` | 5 days |
| Read 1 MB sequentially from HDD (legacy) | `~10–20 ms` | 6 months |
| Same-region cross-AZ RTT | `~0.5–2 ms` | 20 days |
| Cross-continent packet round-trip (US East ↔ West) | `~60–75 ms` | 2 years |
| Trans-oceanic packet round-trip (US ↔ EU / Asia) | `~120–180 ms` | 5 years |

---

## 2. Throughput & Bandwidth Rules of Thumb

| Resource | Typical Bandwidth / Rate |
|---|---|
| Single CPU core integer/branch ops | `~3–5 × 10⁹` ops/sec |
| Main memory bandwidth (server socket) | `~100–300 GB/s` |
| NVMe Gen4/Gen5 SSD sequential read | `~3–10 GB/s` |
| GPU HBM3 bandwidth (e.g., H100) | `~3,350 GB/s` (`~3.35 TB/s`) |
| GPU on-chip SRAM bandwidth | `~20+ TB/s` (why kernel fusion & FlashAttention matter) |
| 100 Gbps datacenter Ethernet | `~12.5 GB/s` theoretical (~10 GB/s practical) |
| Single Postgres/Redis instance | `~10k–100k` simple queries/sec (workload dependent) |

---

## 3. Back-of-the-Envelope Math Cheat Sheet

- **Seconds in a day:** `86,400` ($\approx 10^5$)
- **Seconds in a year:** `31.5M` ($\approx 3 \times 10^7$)
- **1 million requests/day** $\approx 12\text{ QPS}$ average ($\approx 35\text{–}60\text{ QPS}$ peak at 3–5x)
- **1 billion requests/day** $\approx 11,500\text{ QPS}$ average ($\approx 50,000\text{ QPS}$ peak)
- **Availability SLA budgets (downtime per year):**
  - `99%` ("two nines"): `3.65 days`
  - `99.9%` ("three nines"): `8.76 hours`
  - `99.99%` ("four nines"): `52.6 minutes`
  - `99.999%` ("five nines"): `5.26 minutes`

---

## 4. Architectural Implications

1. **Avoid pointer chasing in hot loops:** A single DDR5 cache miss costs ~100 CPU cycles. Contiguous arrays beat linked lists and trees of heap-allocated nodes.
2. **Sequential I/O beats random I/O:** Append-only WALs and LSM-Trees turn scattered random writes into sequential batches.
3. **Never put cross-region RTTs inside tight loops:** One `N+1` query over a 70 ms WAN link adds 7 seconds for 100 items. Batch, pipeline, or push compute to the data.
4. **Compression often pays for itself:** Compressing 1 MB with LZ4 takes microseconds and saves milliseconds of network or disk time.
