# Production Debugging & Profiling Playbook

When something is broken or slow in production, panic guesses waste hours. Use a systematic **hypothesis → measure → narrow** loop.

---

## 1. First 60 Seconds: Triage the Failure Class

Ask four questions before touching code:
1. **What changed recently?** (Deploys, config flags, schema migrations, traffic mix, dependency upgrades, cert expiry.)
2. **Is it localized or global?** (One host/AZ/tenant vs. entire fleet.)
3. **Which golden signal moved first?** (Latency, Traffic, Errors, Saturation.)
4. **Is the bottleneck CPU, Memory, Disk I/O, Network, or Lock Contention?**

---

## 2. Diagnostic Playbook by Symptom

### High CPU / Slow Endpoint
- **Capture a CPU profile / flamegraph** (`pprof`, `py-spy`, `perf`, `async-profiler`) under real load—never optimize blind.
- Look for **wide plateaus**, not tall thin stacks:
  - Hot serialization/regex/JSON parsing loops
  - Accidental $O(N^2)$ scans (e.g., linear scan inside a loop, repeated string concatenation)
  - Excessive GC pressure (allocate-heavy hot paths burning CPU in collection)

### Growing Memory / OOM Kills
- **Check RSS vs. Heap:** Is the process leaking managed objects, or leaking native/C buffers (`mmap`, C extensions, goroutine/thread stacks)?
- **Take two heap snapshots** separated by time/traffic (`t1` and `t2`) and **diff** them—leaks show up as monotonically growing allocation sites.
- Common culprits: unbounded in-memory caches/queues, unclosed response bodies/file descriptors, global registries, goroutines/tasks blocked forever on channels.

### Low CPU + High Latency (The "Hanging" Service)
- **Usually I/O wait, pool exhaustion, or lock contention!**
- Capture a **thread/goroutine dump** (`SIGQUIT`, `pprof /debug/pprof/goroutine?debug=2`, `faulthandler`).
- Look for:
  - Many workers blocked on the exact same mutex or connection pool (`Acquire` / `Lock`)
  - Missing timeouts on outbound HTTP/DB calls (a single hung dependency pins all worker threads)
  - DNS resolution stalls or TCP connection pool starvation (`CLOSE_WAIT` buildup = you forgot to close sockets!)

### File Descriptor / Socket Exhaustion (`EMFILE: too many open files`)
- Inspect `lsof -p <pid>` or `/proc/<pid>/fd`.
- Count by type (`REG` files, `IPv4` sockets, `CLOSE_WAIT` vs `ESTABLISHED`).
- Fix: always close files/HTTP response bodies in `defer` / `with` blocks and bound connection pools.

---

## 3. Root-Cause Isolation Techniques

1. **Binary Search the History (`git bisect`):** If a regression appeared between two known commits, automate a reproducer script and let `git bisect run` pinpoint the exact commit in $O(\log N)$ steps.
2. **Minimal Reproducer:** Strip away frameworks, databases, and queues until you have the smallest standalone script that still reproduces the bug.
3. **Check Timeouts & Retries:** A 2x latency bump on a downstream service often triggers cascading **retry storms** (see `incidents/01-retry-storm/`).
4. **Read the Error Budget & Logs with Request IDs:** Correlate across service boundaries using a single `trace_id` before guessing which hop failed.
