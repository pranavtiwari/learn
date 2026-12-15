# Paper Distillation: *MapReduce: Simplified Data Processing on Large Clusters*

**Authors:** Jeffrey Dean & Sanjay Ghemawat (*OSDI*, 2004) | **Difficulty:** L2 (Builder)  
**Paired Lessons:** `11-01`, `16-03`, [`13-02`](../curriculum/13-simulation-verification/02-tail-at-scale/README.md)

---

## 1. The Core Problem

Processing terabytes of crawl data across 1,000+ commodity machines shouldn't require every application engineer to manually write distributed sockets, shard scheduling, retry logic, and crash recovery code.

How can a **two-function programming model** automatically parallelize work across thousands of machines and survive machine deaths mid-job?

---

## 2. Key Mechanisms & Trade-offs

- **The Functional Abstraction (`Map` + `Shuffle` + `Reduce`):**
  - `Map(k1, v1) → list(k2, v2)`: embarrassingly parallel across input splits (scheduled **on the machine storing the GFS chunk**—moving compute to data!).
  - `Shuffle & Sort`: partitions intermediate keys (`hash(k2) % R`) and sorts by key so each Reducer receives grouped values `Reduce(k2, list(v2))`.
  - `Combiner`: optional local pre-aggregation on the Mapper before network shuffle (huge bandwidth savings for commutative/associative ops like `sum`/`count`).
- **Fault Tolerance Without Checkpointing Distributed State:**
  - Because `Map` and `Reduce` are **deterministic pure functions**, if a worker dies, the Master simply **re-runs** its tasks on another healthy machine!
  - Intermediate Map outputs stay on local Mapper disks; Reduce outputs write atomically to GFS via temp files.
- **Backup Tasks (Taming Stragglers):**
  - Near the end of a job, one slow machine (failing disk, noisy neighbor) delays everyone. The Master speculatively launches **backup copies** of remaining in-flight tasks—completing the job up to **44% faster**!

---

## 3. Production Failure Modes & Subtle Gotchas

- **Hot-Key Skew in Reducers:** If one key (e.g., `null` or `"google.com"`) holds 40% of records, a single Reducer stalls the entire stage (fix: two-phase salted aggregation).
- **Non-Idempotent Side Effects:** If a Map/Reduce task writes to an external DB instead of atomic output files, speculative backup tasks execute the write twice!
- **Disk-Heavy Shuffles:** Materializing every intermediate stage to GFS/disk is slow for iterative ML/SQL—which later motivated in-memory DAG engines like Spark.

---

## 4. Engineer's Takeaway
> Constraining computation to **pure, deterministic, shardable functions** makes distributed fault tolerance and straggler mitigation (speculative re-execution) almost effortless.
