# Software Engineering

> **Build from first principles. Master systems, scale, and craft.**

This is a comprehensive tour of the entire curriculum: 21 modules (tracks), 124 lessons (units), and roughly 170 hours of reading-and-building. Each chapter explains why the domain matters in production, lays out the core mental models you will internalize, maps out every lesson in progression, and summarizes the working artifacts you will have built by the end. Follow the lesson links to inspect detailed theory sections, ASCII diagrams, failure analyses, starter contracts, and automated test suites.

## How to use this book

- **Read in order, or dip in.** Chapters progress from software craftsmanship and algorithms into OS internals, networking, storage, distributed systems, AI, numerical rigor, verification, and full-system capstones. [PATH_SEQUENTIAL.md](PATH_SEQUENTIAL.md) interleaves modules into one guided path; [PATH_BY_LEVEL.md](PATH_BY_LEVEL.md) regroups by tier (`L1` Foundations → `L4` Staff/Principal); [PATH_PAPERS.md](PATH_PAPERS.md) pairs 30 landmark papers with implementation labs.
- **Levels:** `L1` = fundamentals · `L2` = builder · `L3` = systems engineer · `L4` = staff/principal.
- **Status:** ✅ published & tested (124 lessons) · 🗓 planned (0) — all 21 tracks in `curriculum/lesson_plan.json` are implemented, documented, and verified by automated test suites.
- **Each lesson:** ~60–150 minutes. Read the lesson README thoroughly, initialize your sandbox with `./learn start <id>`, implement the starter contract cleanly with zero external dependencies, verify against `./learn test <id>` and `./learn bench <id>`, and use `./learn hint <id> --level 1|2|3` only if blocked.
- **Languages:** Python (craftsmanship, algorithms, security, AI, numerical methods, CRDTs, compression, observability), Go (networking, storage, distributed systems, SRE, simulation, capstones), and Rust (OS internals, compilers, hardware sympathy) — chosen per module to expose the right level of control.

## Contents

1. [Module 00 — Software Craftsmanship & Engineering Foundations](#ch00) (python)
2. [Module 01 — Algorithms & Practical Data Structures](#ch01) (python)
3. [Module 02 — Version Control & Engineering Workflow](#ch02) (python)
4. [Module 03 — Computer Systems, OS & Performance Engineering](#ch03) (rust)
5. [Module 04 — Networking & Web Internals](#ch04) (go)
6. [Module 05 — Storage Systems & Databases](#ch05) (go)
7. [Module 06 — Distributed Systems](#ch06) (go)
8. [Module 07 — Cloud Deployments, Containers & SRE](#ch07) (go)
9. [Module 08 — Cryptography & Security](#ch08) (python)
10. [Module 09 — AI & ML Systems from First Principles](#ch09) (python)
11. [Module 10 — Compilers, Interpreters & Developer Tooling](#ch10) (rust)
12. [Module 11 — Data Engineering, Columnar Storage & Streaming](#ch11) (go)
13. [Module 12 — Hardware Sympathy, Lock-Free Concurrency & GPUs](#ch12) (rust)
14. [Module 13 — Deterministic Simulation, Verification & Reliability](#ch13) (go)
15. [Module 14 — Numerical Computing, Probability & Quantitative Engineering](#ch14) (python)
16. [Module 15 — Browser Internals, Reactive UI & Local-First CRDTs](#ch15) (python)
17. [Module 16 — Large-Scale System Design, APIs & Capstones](#ch16) (go)
18. [Module 17 — Compression & Information Theory](#ch17) (python)
19. [Module 18 — Production Observability, APM & Ops Tooling](#ch18) (python)
20. [Module 19 — User Experience, HCI & Developer Experience](#ch19) (python)
21. [Module 20 — Coding with AI Agents & Agentic Workflows](#ch20) (python)

---

<a id="ch00"></a>

<div style="break-before: page;"></div>

## Module 00 — Software Craftsmanship & Engineering Foundations

**Python · 6 lessons (6 published, 0 planned) · ~6h15m total**

Every complex system in later chapters fails first not because of an exotic distributed-consensus bug, but because of muddy boundaries, untestable globals, silent concurrency hazards, or guesses masquerading as capacity plans. This module builds the engineering habits that keep codebases malleable under pressure: narrow module seams, explicit domain errors, invariant-driven testing, and deterministic root-cause diagnostics.

The arc begins with clean API modeling and modern verification—moving beyond hand-picked unit cases to stateful property tests and mutation fuzzers that surface edge inputs on their own. From there you tackle concurrency primitives (explicit backpressure, condition variables, deadlock-free thread-pool shutdown), back-of-the-envelope quantitative modeling rooted in Jeff Dean's hardware latency numbers and Little's Law, and disciplined refactoring of tangled legacy code through characterization tests.

By establishing these practices before touching sockets, storage engines, or consensus, every system you write later becomes easier to reason about, isolate, benchmark, and evolve without fear.

**You will learn to:**

- Design cohesive modules with narrow interfaces, dependency injection, explicit error hierarchies, and immutable value objects that make illegal states unrepresentable.
- Write deterministic unit tests with lightweight fakes alongside stateful property-based suites with greedy shrinking and seeded byte-mutation fuzzers.
- Instrument code with structured JSON logs and correlation IDs to reconstruct interleaved multi-request timelines and pinpoint root causes without guesswork.
- Build thread-safe `BoundedQueue` and `WorkerPool` primitives using mutexes, condition variables, backpressure blocking, and deterministic shutdown semantics.
- Model QPS, tail amplification, storage footprints, and Little's Law concurrency bounds quantitatively, and refactor legacy scripts safely via seams and characterization tests.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `00-01` | [Clean Code, Modularity & API Design](curriculum/00-foundations/01-clean-code-api-design/README.md) | L1 | 60m | ✅ | Separate domain rules from I/O using frozen dataclasses, explicit typed exceptions, and injected payment/inventory ports. Validate state transitions early so side effects never fire on invalid orders. |
| `00-02` | [Testing Mastery: Unit, Property-Based & Fuzzing](curriculum/00-foundations/02-testing-mastery-property-fuzz/README.md) | L1 | 60m | ✅ | Implement a seeded property-based runner with greedy counterexample shrinking and binary-search minimization alongside a coverage-free mutation fuzzer. Learn to write differential and round-trip oracles that uncover boundary crashes automatically. |
| `00-03` | [Debugging, Logging & Root-Cause Analysis](curriculum/00-foundations/03-debugging-logging-rca/README.md) | L1 | 60m | ✅ | Build a structured JSON logger with context propagation and correlation IDs, then diagnose real injected faults from production-style multi-service event traces. Replaces printf guesswork with reproducible hypothesis testing and timeline reconstruction. |
| `00-04` | [Concurrency: Bounded Queue & Worker Pool](curriculum/00-foundations/04-concurrency-primitives/README.md) | L2 | 60m | ✅ | Implement a blocking `BoundedQueue` backed by locks and condition variables alongside a `WorkerPool` returning `TaskFuture` handles. Avoid lost wakeups, busy spinning, deadlocks on close, and swallowed worker exceptions. |
| `00-05` | [Back-of-the-Envelope Estimation — Jeff Dean's Numbers](curriculum/00-foundations/05-back-of-the-envelope-estimation/README.md) | L2 | 60m | ✅ | Translate hardware latency constants (L1 cache, RAM, SSD, cross-region RTT) and Little's Law (`L = λW`) into throughput, storage, and concurrency-pool budgets. Catch architectural bottlenecks on paper before writing a line of code. |
| `00-06` | [Reading & Refactoring Legacy Codebases — Characterization Tests & Seams](curriculum/00-foundations/06-refactoring-legacy-codebases/README.md) | L2 | 75m | ✅ | Break tight coupling in an untested legacy billing script by introducing clock and storage seams without changing external behavior. Pin existing quirks with characterization tests before safely extracting modular components. |

**You will build:** An order-processing service with clean error contracts, a seeded property/fuzz testing harness, a structured RCA diagnostic kit, a thread-safe bounded worker pool, a hardware-grounded capacity estimator, and a safely modularized legacy billing engine.

<a id="ch01"></a>

<div style="break-before: page;"></div>

## Module 01 — Algorithms & Practical Data Structures

**Python · 7 lessons (7 published, 0 planned) · ~8h15m total**

In real databases, search engines, compilers, and version-control systems, algorithmic complexity on paper is only half the story; CPU cache lines, probe variance, and memory overhead govern real throughput. This module strips away abstract whiteboard puzzles and implements the foundational data structures that actually power production storage, indexing, dependency resolution, and streaming analytics.

You progress from amortized dynamic arrays and cache-conscious open-addressing hash tables through d-ary heaps, DAG topological/SCC algorithms, and Myers' shortest-edit-script diff engine. In the final lessons, you assemble the core primitives behind modern information retrieval and big-data telemetry: radix tries paired with BM25 inverted indexes, and sub-linear probabilistic sketches (Bloom filters, Count-Min Sketch, HyperLogLog).

Every structure is verified not only for functional correctness, but against differential reference models, worst-case load factors, and theoretical error bounds—giving you reusable building blocks for Modules 02, 05, 11, and 16.

**You will learn to:**

- Analyze amortized complexity using potential functions and build cache-friendly dynamic arrays and ring buffers whose performance beats pointer-chasing lists.
- Implement Robin Hood open-addressing hash tables with probe-distance stealing and backward-shift deletion to eliminate tombstone buildup under churn.
- Build indexed d-ary heaps supporting `O(log_d n)` decrease-key alongside ordered trees, DAG topological/cycle diagnostics, Tarjan SCCs, and A* shortest paths.
- Derive and code Eugene Myers' `O(ND)` diff algorithm, compressed radix tries, and positional inverted indexes scored with Okapi BM25 ranking.
- Trade bounded approximation error for massive memory savings using Bloom filters, Count-Min Sketches with heavy-hitter queries, and HyperLogLog cardinality estimators.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `01-01` | [Complexity, Amortization & Memory Layout](curriculum/01-algorithms/01-complexity-amortization-memory-layout/README.md) | L1 | 60m | ✅ | Implement a dynamically resizing array with hysteresis shrinking and a fixed-capacity ring buffer, validating copy counts against potential-method bounds. Explains why contiguous allocation dramatically outperforms linked structures on modern CPUs. |
| `01-02` | [Hash Tables & Robin Hood Hashing](curriculum/01-algorithms/02-robin-hood-hashing/README.md) | L1 | 60m | ✅ | Build an open-addressing hash table using Robin Hood variance reduction ("rich steals from poor") and backward-shift deletion. Eliminate tombstone degradation across heavy insert/delete workloads while honoring strict load-factor resize triggers. |
| `01-03` | [Trees, Heaps & Priority Queues](curriculum/01-algorithms/03-trees-heaps-priority-queues/README.md) | L1 | 60m | ✅ | Implement cache-tuned d-ary binary/quaternary heaps, an indexed priority queue supporting fast key updates, and a self-balancing ordered tree. These structures directly underpin event simulators, graph shortest paths, and task schedulers. |
| `01-04` | [Graphs, Shortest Paths & Dependency Resolution](curriculum/01-algorithms/04-graphs-shortest-paths-dag/README.md) | L2 | 75m | ✅ | Build Kahn's topological sort with deterministic cycle extraction, Tarjan's strongly connected components, Dijkstra, and admissible-heuristic A* pathfinding. Essential machinery for package managers, build graphs, and query planners. |
| `01-05` | [Dynamic Programming & Myers Diff Algorithm](curriculum/01-algorithms/05-dp-myers-diff/README.md) | L2 | 75m | ✅ | Formulate edit distance via dynamic programming before implementing Eugene Myers' linear-space `O(ND)` shortest-edit-script greedy search. Produces unified diffs matching real developer tooling without quadratic memory explosion. |
| `01-06` | [Tries, Inverted Indexes & Full-Text Search](curriculum/01-algorithms/06-tries-inverted-indexes/README.md) | L2 | 75m | ✅ | Combine a path-compressed radix trie for fast prefix autocomplete with a positional inverted index supporting Boolean queries, exact phrase matching, and Okapi BM25 relevance scoring. Forms the single-node foundation for Capstone `16-03`. |
| `01-07` | [Probabilistic Data Structures: Bloom Filter, CMS & HLL](curriculum/01-algorithms/07-probabilistic-data-structures/README.md) | L3 | 90m | ✅ | Implement bit-packed Bloom filters (used in LSM SSTables to skip cold disk reads), Count-Min Sketches with conservative conservative-style upper bounds, and HyperLogLog with harmonic-mean bias correction for billion-item cardinality estimation. |

**You will build:** An amortized array and ring buffer, a Robin Hood hash map validated against Python's `dict`, an indexed priority queue and DAG analyzer, a Myers diff engine, a full-text search index with BM25, and a production-grade probabilistic sketch library.

<a id="ch02"></a>

<div style="break-before: page;"></div>

## Module 02 — Version Control & Engineering Workflow

**Python · 5 lessons (5 published, 0 planned) · ~5h45m total**

Version control and build pipelines are often treated as opaque CLI incantations, yet under the hood they are crisp applications of content-addressed immutable DAGs, delta compression, and hermetic caching. Once you build Git's object model and binary packfile format yourself, detached HEADs, three-way merges, and rebases become straightforward graph transformations.

This module starts by implementing blobs, trees, commits, and refs whose SHA-1 digests match `git hash-object` byte for byte. You then build history operations—lowest-common-ancestor merge-base search, cherry-pick, interactive rebase planning, reflog recovery, and binary bisect—before scaling up to CI merge queues, SemVer release automation, a hermetic Bazel-style build runner, and Git packfiles with copy/insert delta instructions.

Every system here shares one invariant: separating *what* an artifact contains (identified by cryptographic digest) from *how* it is stored or scheduled, enabling deduplication, reproducibility, and lock-free collaboration.

**You will learn to:**

- Implement a content-addressed object database storing zlib-compressed `blob`, `tree`, and `commit` objects with exact Git SHA-1 header hashing.
- Traverse commit DAGs to compute lowest common ancestors (`merge-base`), plan linear/interactive rebases, execute automated `git bisect`, and recover orphaned commits from reflogs.
- Automate deterministic CI gates, semantic versioning from conventional commits, release changelogs, and speculative merge-queue conflict detection.
- Build a hermetic incremental build runner (mini-Bazel) whose action cache keys cleanly on input file digests, command args, and toolchain signatures.
- Implement copy/insert binary delta encoding, packfile `.idx`/`.pack` indexing with fan-out binary search, and conflict-annotating three-way merge (`<<<<` / `====` / `>>>>`).

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `02-01` | [Git Internals from Scratch](curriculum/02-version-control/01-git-internals/README.md) | L1 | 60m | ✅ | Build a binary-compatible mini-Git repository supporting `hash-object`, tree serialization sorted by Git's directory convention, immutable commits, symbolic refs, and tree diffs. Your generated object hashes match real `git` CLI output identically. |
| `02-02` | [Branching, Rebasing, Bisect & History Recovery](curriculum/02-version-control/02-branching-rebasing-bisect/README.md) | L1 | 60m | ✅ | Implement programmatic commit DAG traversal for multi-parent merge bases, cherry-pick patch application, squash/fixup/reorder rebase plans, automated regression bisection, and reflog recovery. Turns scary history surgery into deterministic graph operations. |
| `02-03` | [Code Review, CI Pipelines & Release Engineering](curriculum/02-version-control/03-code-review-ci-release/README.md) | L2 | 60m | ✅ | Engineer deterministic CI validation runners, conventional-commit SemVer bumping, automated changelog generation, and batched merge-queue bisection. Solves the broken-main-branch problem when dozens of engineers merge concurrently. |
| `02-04` | [Content-Addressed Incremental Build Runner — Mini Bazel / Make](curriculum/02-version-control/04-incremental-build-runner/README.md) | L2 | 75m | ✅ | Build a DAG-scheduled incremental build system using content-addressed action caches rather than flaky file timestamps. Detects missing declared inputs and guarantees identical outputs regardless of machine or build history. |
| `02-05` | [Packfiles, Delta Compression & Three-Way Merge Engine](curriculum/02-version-control/05-packfiles-delta-three-way-merge/README.md) | L3 | 90m | ✅ | Compress redundant snapshot chains into Git-style binary delta instructions stored inside indexed `.pack`/`.idx` bundles with CRC verification. Pair it with a line-level three-way merge engine emitting standard conflict markers on overlapping edits. |

**You will build:** A Git-compatible object store and DAG history toolkit, a release/merge-queue orchestrator, a content-addressed incremental build cache, and a binary packfile compressor paired with a three-way merge resolver.

<a id="ch03"></a>

<div style="break-before: page;"></div>

## Module 03 — Computer Systems, OS & Performance Engineering

**Rust · 6 lessons (6 published, 0 planned) · ~8h15m total**

High-level languages insulate you from endianness, struct padding, page tables, file descriptors, and CPU cache hierarchy—until a latency spike, an OOM kill, or cross-architecture wire corruption forces you down to the metal. Written in Rust, this chapter makes low-level memory layout, process isolation, and kernel boundaries concrete and type-safe.

Starting from checked zero-copy wire serialization and a POSIX shell built on `fork`/`exec`/pipelines/job control, the track culminates in production forensics: folding stack samples into differential flamegraphs, catching leaked file descriptors, and isolating lock-contention bottlenecks. The L3 units complete the systems arc with a reactor-based async runtime from scratch, 10x CPU cache optimization, and custom slab/GC memory allocators.

Whether you write Rust in production or Go/Python services atop Linux, understanding how kernels schedule processes, manage virtual memory, and feed CPU cache lines eliminates whole categories of blind debugging.

**You will learn to:**

- Encode and decode explicit-endian binary frames, LEB128/zigzag varints, CRC-16 checksummed records, and lifetime-checked zero-copy buffer slices without panicking on corrupt input.
- Build a POSIX shell supporting tokenization, quoted strings, multi-stage descriptor pipelines, file redirections, background job groups, and OS signal forwarding.
- Construct reactor loops over non-blocking readiness APIs (`kqueue`/`epoll`), cooperative Rust `Future`/`Waker` executors, and timer wheels.
- Diagnose and eliminate L1/L2 cache misses, false sharing, branch mispredictions, and excess heap allocations, plus implement slab allocators and mark-sweep GC.
- Parse stack-sample traces into folded flamegraph deltas, detect open file-descriptor leaks, and compute lock-wait contention matrices for production postmortems.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `03-01` | [Bits, Memory, Pointers & Binary Serialization](curriculum/03-systems-os/01-bits-memory-binary-serialization/README.md) | L1 | 60m | ✅ | Implement explicit-endian primitives, unsigned LEB128 and signed zigzag varints, CRC-16/CCITT-validated length-prefixed frames, and lifetime-borrowed zero-copy readers in Rust. Teaches strict bounds validation so malformed wire bytes produce clean errors instead of panics or UB. |
| `03-02` | [Processes, Virtual Memory & Unix Shell from Scratch](curriculum/03-systems-os/02-unix-shell-from-scratch/README.md) | L2 | 90m | ✅ | Build a Unix command shell handling quoting/escaping, arbitrary-length pipeline stages, file-descriptor redirection, process-group job control, and builtins. Makes Unix process creation, pipe descriptor inheritance, and `waitpid` status semantics crystal clear. |
| `03-03` | [Event Loops, Non-Blocking I/O & Async Runtimes](curriculum/03-systems-os/03-event-loops-async-runtimes/README.md) | L3 | 90m | ✅ | Implement a single-threaded I/O reactor (`poll`/`kqueue`/`epoll` model), a cooperative `Future`/`Waker` executor, and a hashed timer wheel for non-blocking sockets. Explains how async runtimes scale to thousands of concurrent connections on one OS thread. |
| `03-04` | [CPU Caches, Profiling & 10x Performance Optimization](curriculum/03-systems-os/04-cpu-caches-profiling-optimization/README.md) | L3 | 90m | ✅ | Optimize slow data-processing kernels using cache-line blocking, arena allocation, data partitioning, and branchless arithmetic against strict wall-clock speedup gates. Shows why L1/L3 cache locality often dominates asymptotic instruction count. |
| `03-05` | [Memory Allocators & Garbage Collection](curriculum/03-systems-os/05-memory-allocators-gc/README.md) | L3 | 90m | ✅ | Build a coalescing free-list/segregated-slab allocator with boundary tags alongside a tri-color mark-and-sweep collector over cyclic object graphs. Illuminates internal/external fragmentation and GC pause trade-offs directly inside your runtime. |
| `03-06` | [Linux & Production Forensics — FD Leaks, Thread Dumps & Flamegraphs](curriculum/03-systems-os/06-linux-production-forensics/README.md) | L2 | 75m | ✅ | Build diagnostic tooling in Rust that parses raw stack dumps into differential flamegraphs, detects unclosed file-descriptor growth across snapshots, and isolates mutex contention hotspots. Equips you with repeatable triage steps during live CPU/FD incidents. |

**You will build:** A zero-copy checked wire codec, a working POSIX shell, an async I/O reactor, cache-optimized kernels, a custom allocator + mark-sweep GC, and a stack/FD forensics analyzer.

<a id="ch04"></a>

<div style="break-before: page;"></div>

## Module 04 — Networking & Web Internals

**Go · 8 lessons (8 published, 0 planned) · ~11h00m total**

Every network abstraction lies slightly: TCP gives you a reliable *byte stream* with zero message boundaries, DNS packets embed compressed pointer graphs, HTTP/1.1 pipelines stall behind head-of-line slow responses, and packets across real networks arrive late, duplicated, or out of order. Treating networking libraries as magic leaves you helpless when `CLOSE_WAIT` leaks exhaust descriptors, NAT tables drop idle flows, or slow upstreams cascade into timeouts.

This chapter builds the core internet protocols directly atop raw TCP and UDP sockets in Go, without leaning on `net/http` or third-party codecs. You start with length-prefixed framing and datagram multiplexing, write an HTTP/1.1 server tested against Go's standard HTTP client, parse RFC 1035 DNS packets with pointer-loop defense, construct an L7 proxy with token-bucket rate limiting, implement HTTP/2 binary stream multiplexing with window flow control, and engineer reliable AIMD congestion-controlled delivery over lossy UDP. The final two lessons extend the arc to real-time protocols (`WebSockets`, SSE, and QUIC streams) and hands-on IP/NAT/socket packet forensics (`ss`, `dig`, `tcpdump`, `curl -v`).

By implementing each layer from raw frames up—and reading packet captures methodically—reverse proxies, load balancers, RPC retries, and flow-control backpressure turn from buzzwords into predictable state machines.

**You will learn to:**

- Handle TCP partial reads, coalesced writes, per-message deadlines, and clean half-closes via length-prefixed binary framing and UDP demultiplexers.
- Parse and format HTTP/1.1 wire frames, `Content-Length` bodies, case-insensitive headers, `keep-alive` loops, and 404/405 routing directly over `net.Conn`.
- Encode and decode RFC 1035 DNS packets safely—handling cyclic compression pointers—and build an iterative/recursive caching DNS resolver.
- Protect upstreams with L7 Power-of-Two-Choices load balancing, active/passive health checks, and per-tenant token-bucket limiters, plus HTTP/2 binary frame multiplexing and window flow control.
- Build a reliable ordered transport protocol over lossy UDP (ARQ, selective ACKs, EWMA RTT, AIMD), plus WebSocket/SSE/QUIC real-time streaming and `ss`/`dig`/`tcpdump` forensics.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `04-01` | [Sockets, TCP/UDP & Length-Prefixed Framing](curriculum/04-networking/01-sockets-tcp-udp-framing/README.md) | L1 | 60m | ✅ | Eliminate TCP message-boundary bugs with explicit 4-byte length-prefixed binary frames, oversized-frame rejection, read/write deadlines, and concurrent UDP packet demultiplexers. Reveals why naive `conn.Read()` calls break under chunking or coalescing. |
| `04-02` | [HTTP/1.1 Server from Raw Sockets](curriculum/04-networking/02-http-from-sockets/README.md) | L2 | 90m | ✅ | Build a compliant HTTP/1.1 server on raw `net.Listener` without importing `net/http`, implementing buffered request parsing, case-insensitive headers, exact body reads, `404`/`405` routing, and persistent `keep-alive` connection loops. Validated directly against Go's stdlib `http.Client`. |
| `04-03` | [DNS Packet Parser & Resolver Client](curriculum/04-networking/03-dns-packet-parser-resolver/README.md) | L2 | 75m | ✅ | Implement an RFC 1035 binary DNS codec supporting multi-label names and compression pointers (with strict cycle/bounds guards) alongside a TTL-respecting iterative/recursive resolver. Uncovers why stale DNS caches and truncation cause subtle multi-region outages. |
| `04-04` | [L7 Load Balancer & Token-Bucket Rate Limiter](curriculum/04-networking/04-l7-load-balancer-rate-limiter/README.md) | L3 | 90m | ✅ | Construct an L7 reverse proxy combining Power-of-Two-Choices backend selection, active/passive health probes, and per-tenant refillable token-bucket rate limits. Teaches how to shield saturated backends and isolate noisy neighbors before requests amplify. |
| `04-05` | [HTTP/2 Framing, Multiplexing & Flow Control](curriculum/04-networking/05-http2-framing-multiplexing/README.md) | L3 | 90m | ✅ | Implement HTTP/2's binary 9-byte frame layer, concurrent stream state machines, `WINDOW_UPDATE` connection/stream flow control, and priority multiplexing. Demonstrates firsthand how multiplexing fixes TCP-layer HTTP/1.1 head-of-line blocking—and its own limits. |
| `04-06` | [Reliable Transport over UDP — Congestion Control & ARQ](curriculum/04-networking/06-reliable-transport-over-udp/README.md) | L3 | 90m | ✅ | Build a reliable ordered stream protocol over drop-and-reorder UDP channels using sequence numbers, selective ACKs, exponential RTO backoff (EWMA RTT), and AIMD congestion windows. Connects QUIC/TCP transport math directly to real congestion collapse scenarios. |
| `04-07` | [Real-Time Protocols & HTTP/3: WebSockets, SSE and QUIC Streams](curriculum/04-networking/07-realtime-http3-quic-framing/README.md) | L3 | 90m | ✅ | Implement RFC 6455 WebSocket upgrade/masking frames and Server-Sent Events directly over raw `net.Listener`, paired with a deterministic QUIC stream multiplexer. Contrasts bidirectional persistent frames against independent UDP stream recovery when packets drop. |
| `04-08` | [Socket Limits, IP/NAT & Network Debugging Lab (ss, dig, tcpdump, curl -v)](curriculum/04-networking/08-socket-limits-network-debugging/README.md) | L2 | 75m | ✅ | Build a network forensics analyzer in Go that parses captured socket tables, DNS lookups, packet dumps, and verbose TLS/HTTP traces to localize failures cleanly. Pinpoints MTU black holes, ephemeral port/conntrack exhaustion, and broken middleboxes from raw wire evidence. |

**You will build:** A length-prefixed wire multiplexer, a raw-socket HTTP/1.1 server, a caching DNS client, an L7 rate-limiting proxy, an HTTP/2 frame muxer, and a congestion-controlled reliable UDP transport plus WebSocket/SSE/QUIC streaming and a network-forensics analyzer.

<a id="ch05"></a>

<div style="break-before: page;"></div>

## Module 05 — Storage Systems & Databases

**Go · 7 lessons (7 published, 0 planned) · ~11h15m total**

Databases stop feeling mysterious the day you implement how bytes hit disk and survive a power loss halfway through a write. Storage architecture is fundamentally an engineering trade-off across three costs described by the RUM Conjecture: Read overhead, Update/write overhead, and Memory footprint. No single layout wins all three.

In this module you construct all major storage-engine families from raw `os.File` syscalls in Go. You start with crash-safe durability in a CRC-checksummed Write-Ahead Log, extend it to a log-structured hash index (Bitcask), build both a leveled LSM-Tree (memtable + immutable SSTables + Bloom filters) and an in-place slotted-page B+Tree with an LRU buffer pool, then layer a Volcano iterator query engine and MVCC/SSI transactions on top. Finally, you turn internal index knowledge outward by mastering composite B-Tree selectivity and cost-based SQL optimization.

Every database lesson directly feeds Module 06 (replication, consensus) and Module 16 (`16-02` Distributed KV Store and `16-03` Distributed Search).

**You will learn to:**

- Guarantee crash durability using sequential append-only Write-Ahead Logs with CRC32 checksums, `fsync` discipline, and partial torn-tail recovery.
- Implement both major KV paradigms: Bitcask's `KeyDir` + compaction alongside an LSM-Tree (skiplist memtable, sorted SSTable blocks, Bloom filters, and leveled compaction).
- Manage fixed-size slotted pages, page-frame pinning, dirty-page writeback, node splits/merges, and leaf range scans inside a disk-backed B+Tree and buffer pool.
- Execute SQL-like physical plans via composable Volcano iterators (Filter, Project, Hash Join, External Merge Sort) and understand composite index column order, covering scans, and selectivity.
- Enforce Snapshot Isolation (first-committer-wins) and true Serializable Snapshot Isolation (SSI `rw`/`wr`/`ww` danger-cycle detection) with watermarked garbage collection.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `05-01` | [Crash-Safe Write-Ahead Log (WAL)](curriculum/05-storage-systems/01-write-ahead-log/README.md) | L2 | 75m | ✅ | Build an append-only segmented Write-Ahead Log using framed binary records, CRC32 integrity checksums, configurable `fsync` policies, and deterministic torn-tail truncation on reopen. Forms the durability backbone of both databases and Raft logs. |
| `05-02` | [Bitcask Key-Value Store with Compaction](curriculum/05-storage-systems/02-bitcask-kv/README.md) | L2 | 90m | ✅ | Implement Riak's Bitcask engine: an append-only data log paired with an in-memory `KeyDir` offset map giving O(1) disk seeks per read. Handle deletes via tombstones and reclaim dead space with atomic merge-compaction and hint files. |
| `05-03` | [LSM-Trees, Memtables & SSTables](curriculum/05-storage-systems/03-lsm-trees-memtables-sstables/README.md) | L3 | 105m | ✅ | Construct a write-optimized Log-Structured Merge-Tree combining a sorted skiplist memtable, WAL durability, immutable SSTable files with sparse fence indexes and Bloom filters, and multi-level background compaction. Explains write vs. read vs. space amplification firsthand. |
| `05-04` | [Disk-Backed B+Tree Index](curriculum/05-storage-systems/04-disk-backed-bplustree/README.md) | L3 | 120m | ✅ | Build a read-optimized 4KB-paged B+Tree over an LRU Buffer Pool Manager with pin counts, eviction, node splitting, leaf redistribution/merging, and sibling-linked range scans. Exposes the random-I/O and latching trade-offs behind Postgres and InnoDB. |
| `05-05` | [Volcano Query Execution Engine](curriculum/05-storage-systems/05-volcano-query-execution-engine/README.md) | L3 | 90m | ✅ | Implement the classic pull-based `Open()`/`Next()`/`Close()` iterator model covering sequential/index scans, selection predicates, projections, hash joins, and spilled external sort-merge joins. Shows how streaming pipelines evaluate arbitrarily large tables in bounded RAM. |
| `05-06` | [Transactions, ACID & Snapshot Isolation (MVCC)](curriculum/05-storage-systems/06-transactions-acid-mvcc/README.md) | L4 | 120m | ✅ | Build Multi-Version Concurrency Control supporting repeatable snapshots without reader-writer blocking, first-committer-wins conflict checks, predicate range-scan tracking, full SSI cycle detection against write skew and read-only anomalies, and watermark GC. Pairs directly with the ANSI SQL Isolation critique paper. |
| `05-07` | [SQL Mastery, Composite Indexes & Query Plan Optimization](curriculum/05-storage-systems/07-sql-mastery-query-optimization/README.md) | L2 | 75m | ✅ | Design composite B-Tree index ordering (equality-sort-range), covering index-only scans, selectivity histograms, and cost-based join ordering in an educational query planner. Turns `EXPLAIN ANALYZE` diagnosis from folklore into quantitative cost arithmetic. |

**You will build:** A crash-safe WAL, three distinct KV engines (Bitcask, LSM-Tree, B+Tree), a Volcano streaming executor, an MVCC+SSI transactional engine, and a cost-based query optimizer.

<a id="ch06"></a>

<div style="break-before: page;"></div>

## Module 06 — Distributed Systems

**Go · 6 lessons (6 published, 0 planned) · ~9h00m total**

A single machine can mostly pretend partial failure doesn't exist; across a network, packets drop, clocks drift backwards, links split cleanly in two, and slow nodes look dead while still mutating state. Distributed systems engineering is the discipline of turning those unreliable primitives into clear safety and liveness guarantees.

This module builds the complete conceptual ladder in Go. You begin with edge resilience (jittered backoff, retry budgets, circuit breakers, idempotency keys) and causal ordering without wall clocks (Lamport timestamps, Vector Clocks, sibling reconciliation). Next come partitioning and replication: consistent hashing with virtual nodes and Dynamo-style tunable quorums (`W + R > N`, hinted handoff, read repair, Merkle anti-entropy), culminating in the two L4 cornerstones—full Raft consensus (including the subtle Figure 8 safety rule) and cross-shard atomicity contrasting WAL-backed 2PC with transactional Outbox + Saga compensation.

Paired with papers by Lamport, DeCandia (*Dynamo*), and Ongaro & Ousterhout (*Raft*), these labs give you the core vocabulary behind FoundationDB, Etcd, CockroachDB, and Kafka.

**You will learn to:**

- Survive network partial failure without triggering retry storms using full-jitter exponential backoff, token-bucket retry budgets, circuit breakers, and server-side idempotency stores.
- Track causality across disconnected nodes via Lamport timestamps and Vector Clocks, surfacing concurrent conflicting sibling writes deterministically instead of silently dropping updates with LWW clocks.
- Distribute keys cleanly via consistent hash rings with bounded virtual-node skew and distinct physical-host preference lists.
- Tune Dynamo consistency (`W + R > N`), heal degraded replicas with hinted handoff, read repair, and Merkle-tree anti-entropy, and understand when sloppy quorums sacrifice linearizability.
- Implement deterministic Raft state machines (elections, log conflict overwriting, Figure 8 current-term commit rule) alongside crash-recoverable 2PC vs. transactional Outbox + Saga workflows.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `06-01` | [Failure Modes, Retries, Circuit Breakers & Idempotency](curriculum/06-distributed-systems/01-resilient-rpcs-idempotency/README.md) | L2 | 75m | ✅ | Defend RPC callers and backends using bounded full-jitter backoff, retry budgets that cap amplification under brownouts, three-state circuit breakers, and deduplicating idempotency keys. Establishes the baseline safety contract every remote call needs. |
| `06-02` | [Logical Clocks, Causality & Vector Clocks](curriculum/06-distributed-systems/02-logical-vector-clocks/README.md) | L3 | 75m | ✅ | Implement Lamport clocks for total ordering, Vector Clocks for exact happens-before vs. concurrent partial ordering, and a Dynamo-style causal KV store that preserves conflicting sibling writes for client resolution. Exposes why NTP wall-clock timestamps lose data under partitions. |
| `06-03` | [Partitioning & Consistent Hashing](curriculum/06-distributed-systems/03-consistent-hashing/README.md) | L3 | 75m | ✅ | Build a consistent hash ring with configurable virtual nodes to balance load variance across heterogeneous shards while moving only ~`1/N` keys on node add/remove. Enforce distinct-physical-node replication preferences across virtual ring positions. |
| `06-04` | [Replication: Leader-Follower & Dynamo Quorums](curriculum/06-distributed-systems/04-replication-quorums/README.md) | L3 | 90m | ✅ | Implement tunable `W + R > N` quorum reads and writes, sloppy-quorum hinted handoff during transient failures, asynchronous read repair, and Merkle-tree anti-entropy sync. Lets you observe stale reads and split-brain divergence empirically when quorums do not overlap. |
| `06-05` | [Consensus: Raft Leader Election & Log Replication](curriculum/06-distributed-systems/05-raft-consensus/README.md) | L4 | 120m | ✅ | Construct a pure, tick-driven Raft state machine covering randomized elections, up-to-date log voting restrictions, backtracking log repair, and the Figure 8 invariant (never committing prior-term entries purely by count). Tested under repeated partitions and leader failovers. |
| `06-06` | [Distributed Transactions (2PC) & Outbox Pattern](curriculum/06-distributed-systems/06-distributed-transactions-2pc-outbox/README.md) | L4 | 105m | ✅ | Implement Two-Phase Commit with WAL-persisted coordinator/participant recovery, key prepare locking, and abort-if-uncertain rules—then contrast its blocking nature against the non-blocking transactional Outbox relay and reverse-order Saga compensation. Clarifies exactly when teams choose ACID vs. eventual consistency. |

**You will build:** An edge-resilient RPC wrapper, a causal vector-clock KV store, a consistent-hash ring, a quorum storage cluster, a safety-verified Raft engine, and a recoverable 2PC + Outbox/Saga transaction coordinator.

<a id="ch07"></a>

<div style="break-before: page;"></div>

## Module 07 — Cloud Deployments, Containers & SRE

**Go · 5 lessons (5 published, 0 planned) · ~7h00m total**

Writing correct application logic is half the job; packaging, scheduling, rolling out, and observing that code reliably in production is the other half. Cloud-native infrastructure frequently feels like YAML mysticism until you realize containers are just Linux kernel primitives, Kubernetes is a set of level-triggered state reconcilers, and SRE alerting is applied queuing math and error budgets.

This chapter demystifies the cloud control plane in Go. You unpack OCI container image layers and implement namespace/cgroup isolation models, write level-triggered Kubernetes reconciliation controllers with rate-limited workqueues and Pod Disruption Budgets, build a Terraform-like declarative DAG diff/apply engine with automated canary rollouts, and wire an observability pipeline with Prometheus histograms, W3C tracing, and multi-window SLO burn-rate alerts. An L4 chaos-engineering lab completes the module by testing bulkhead isolation against metastable failure loops.

Together, these lessons link Linux kernel mechanics (`03-02`, `03-06`) to production service operation (`16-05` API Gateway and `18-*` Observability).

**You will learn to:**

- Unpack OCI whiteout layers deterministically and understand how mount/PID/network namespaces and cgroup memory/CPU limits isolate container workloads.
- Implement level-triggered Kubernetes control loops with edge-coalescing workqueues, owner-reference garbage collection, readiness probes, and Pod Disruption Budgets.
- Build a declarative infrastructure-as-code planner/applier that computes topological resource diffs, flags configuration drift, and executes metric-gated progressive canary rollouts.
- Measure service health accurately using cumulative bucket histograms, W3C `traceparent` trace trees, and Google SRE multi-window error-budget burn-rate alerts.
- Design blast-radius-bounded chaos experiments that test adaptive load shedding against metastable retry storms and gray failures.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `07-01` | [Containers from Scratch & Multi-Stage Dockerfiles](curriculum/07-cloud-sre/01-containers-from-scratch/README.md) | L2 | 75m | ✅ | Implement OCI image manifest/layer unpacking (including `.wh.*` whiteout deletions), rootfs overlay resolution, and namespace/cgroup resource limit enforcement models. Explains why multi-stage builds shrink attack surfaces and pull latency. |
| `07-02` | [Kubernetes Control Loops & Production Manifests](curriculum/07-cloud-sre/02-kubernetes-control-loops/README.md) | L2 | 90m | ✅ | Build a declarative replica-set reconciler driven by level-triggered observe-diff-act loops, deduplicating workqueues, exponential requeue backoff, owner-reference cascades, and Pod Disruption Budgets. Clarifies why edge-triggered scripts break under missed events. |
| `07-03` | [Declarative IaC Diff/Apply & Canary Rollouts](curriculum/07-cloud-sre/03-declarative-iac-canary-rollouts/README.md) | L3 | 90m | ✅ | Engineer a Terraform-style resource dependency DAG planner that computes create/update/destroy plans, detects out-of-band state drift, and drives progressive traffic-shifting canary stages with automatic error-rate rollback. Prevents half-applied infrastructure outages. |
| `07-04` | [Observability: Metrics, Structured Logs & Tracing](curriculum/07-cloud-sre/04-observability-metrics-logs-tracing/README.md) | L3 | 75m | ✅ | Implement lock-free counters, bucketed latency histograms with quantile interpolation, W3C TraceContext span propagation, and Google SRE multi-window SLO burn-rate alerts. Connects telemetry directly to fast page-worthy vs. ticket-worthy incident detection. |
| `07-05` | [Chaos Engineering & Cascading Failure Recovery](curriculum/07-cloud-sre/05-chaos-engineering-cascading-recovery/README.md) | L4 | 90m | ✅ | Simulate a multi-tier microservice mesh under latency spikes, packet drops, and cold caches to observe metastable failure loops firsthand. Tune bulkheads, adaptive concurrency limits, and steady-state chaos probes so systems degrade gracefully instead of collapsing. |

**You will build:** An OCI container layer/isolation engine, a Kubernetes control-loop reconciler, a declarative IaC diff/canary controller, and an SLO-driven observability toolkit.

<a id="ch08"></a>

<div style="break-before: page;"></div>

## Module 08 — Cryptography & Security

**Python · 8 lessons (8 published, 0 planned) · ~10h30m total**

Security flaws rarely break the underlying math of AES or SHA-256—they break around it: byte-by-byte equality comparisons that leak secrets over microsecond timing channels, unauthenticated CBC encryption vulnerable to padding oracles, `alg=none` JWT trust bugs, naive SQL string formatting, or re-identifying individuals through aggregate queries. You only truly trust these defenses once you write both the vulnerable code and the working exploit yourself.

This complete 8-unit track builds cryptography and application security from first principles in pure stdlib Python. The first half implements constant-time compares, RFC 2104 HMAC-SHA256, salted PBKDF2 password hashing, CBC padding-oracle decryption attacks vs. RFC 8439 ChaCha20/Encrypt-then-MAC AEAD, safe-prime Diffie-Hellman, deterministic Schnorr signatures, domain-separated Merkle trees, and a TLS 1.3 handshake + X.509 validator. The second half tackles system and data security: OAuth2 PKCE + JWT defense + a Google Zanzibar ReBAC engine, live SQLi/SSRF/XSS/timing-attack labs, capability sandboxes + SLSA provenance + STRIDE policy checks, and differential privacy.

Every cryptographic primitive and vulnerability defense here pairs directly with `guides/crypto-decision-table.md` so you never reach for the wrong primitive or custom-roll unsafe shortcuts in production.

**You will learn to:**

- Implement constant-time byte comparisons, RFC 2104 HMAC-SHA256, salted PBKDF2 password storage, and expiring signed tokens free of length-extension and timing leaks.
- Execute a live PKCS#7 CBC padding-oracle decryption attack, then neutralize it using RFC 8439 ChaCha20 and Encrypt-then-MAC authenticated encryption (AEAD).
- Construct Diffie-Hellman key exchange, deterministic Schnorr signatures, domain-separated Merkle inclusion/consistency proofs, and a TLS 1.3 1-RTT key-schedule + PKI chain verifier.
- Eliminate JWT algorithm-confusion bugs, enforce OAuth2 PKCE state validation, build a Google Zanzibar-style tuple ReBAC authorizer, and defend against SQLi, SSRF metadata bypasses, XSS, and path traversal.
- Enforce least-privilege sandboxing, verify signed SLSA/SBOM supply-chain provenance, tokenize PII deterministically, and implement `ε`-differentially private Laplace/Gaussian mechanisms under composed privacy budgets.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `08-01` | [Hashing, HMAC, Constant-Time & Password KDFs](curriculum/08-cryptography-security/01-hashing-hmac-kdf/README.md) | L1 | 60m | ✅ | Implement constant-time comparisons, RFC 2104 HMAC-SHA256 directly over raw SHA-256, salted iterated PBKDF2 password hashes, and signed expiring tokens. Eliminates length-extension vulnerabilities and password-database rainbow-table exposure. |
| `08-02` | [Symmetric Encryption, Padding Oracles & AEAD](curriculum/08-cryptography-security/02-symmetric-aead/README.md) | L2 | 90m | ✅ | Implement PKCS#7 padding and CBC encryption, then write a 256-query-per-byte padding oracle attack that decrypts arbitrary ciphertexts without the key. Follow it by building RFC 8439 ChaCha20 and Encrypt-then-MAC AEAD so tampered ciphertexts reject instantly. |
| `08-03` | [Public-Key Crypto, Diffie-Hellman & Merkle Proofs](curriculum/08-cryptography-security/03-public-key-merkle/README.md) | L2 | 75m | ✅ | Build safe-prime Diffie-Hellman key agreement, deterministic Schnorr signatures (eliminating catastrophic nonce-reuse key recovery), and domain-separated Merkle audit/inclusion proofs. Reveals how TLS key exchange, Git commits, and Certificate Transparency establish trust. |
| `08-04` | [TLS 1.3 Handshake, PKI & X.509 Certificate Chains](curriculum/08-cryptography-security/04-tls13-pki-x509/README.md) | L3 | 90m | ✅ | Implement the HKDF key-derivation schedule and transcript-authenticated 1-RTT TLS 1.3 handshake state machine alongside X.509 certificate chain, SAN wildcard, and validity-window validation. Demystifies every byte exchanged before an HTTPS request sends data. |
| `08-05` | [AuthN/AuthZ at Scale: OAuth2, JWT Pitfalls & Mini Zanzibar (ReBAC)](curriculum/08-cryptography-security/05-authn-authz-oauth2-zanzibar/README.md) | L2 | 75m | ✅ | Harden JWT verification against `alg=none` and RS256-to-HS256 confusion attacks, build an OAuth2 PKCE authorization server, and implement a Google Zanzibar relation-tuple graph evaluator. Covers both identity tokens and fine-grained hierarchical permissions. |
| `08-06` | [Web & Systems Exploitation/Defense (SQLi, SSRF, XSS, Timing Attacks)](curriculum/08-cryptography-security/06-web-systems-exploitation-defense/README.md) | L3 | 90m | ✅ | Reproduce real exploits against vulnerable handlers—SQL injection, cloud metadata SSRF IP bypasses, context-dependent XSS, zip-slip path traversal, and timing side channels—and verify strict allowlist/parameterized defenses. Builds offensive intuition that stops naive regex filtering. |
| `08-07` | [Threat Modeling (STRIDE), Sandboxing & Supply Chain Security](curriculum/08-cryptography-security/07-threat-modeling-sandboxing-supply-chain/README.md) | L3 | 75m | ✅ | Build capability-token execution sandboxes, signed SLSA provenance and SBOM attestation verifiers, and automated STRIDE architectural policy checks. Shifts security left into system boundaries and dependency pipelines rather than afterthought audits. |
| `08-08` | [Privacy Engineering: PII Redaction & Differential Privacy (ε-DP)](curriculum/08-cryptography-security/08-privacy-engineering-dp/README.md) | L3 | 75m | ✅ | Implement deterministic HMAC PII tokenization, k-anonymity equivalence checks, and bounded-sensitivity Laplace/Gaussian `ε`-differential privacy aggregators with cumulative privacy-budget accounting. Teaches how aggregate telemetry leaks individuals unless noise scales to query sensitivity. |

**You will build:** A cryptographic primitive suite (HMAC, PBKDF2, ChaCha20/AEAD, Diffie-Hellman, Schnorr, Merkle, TLS 1.3), a padding-oracle and web-exploit testbed, a Zanzibar ReBAC engine, a supply-chain verifier, and a differential-privacy query engine.

<a id="ch09"></a>

<div style="break-before: page;"></div>

## Module 09 — AI & ML Systems from First Principles

**Python · 7 lessons (7 published, 0 planned) · ~9h45m total**

Modern ML frameworks make it dangerously easy to train or deploy language models without understanding why gradients explode, why attention scales quadratically, why BPE merges split UTF-8 weirdly, or why an RAG agent silently leaks data under indirect prompt injection. Removing PyTorch forces every shape, gradient accumulation rule, numerical stabilization trick, and security boundary into plain view.

Following an end-to-end "Mini-GPT + Production Agent" arc in zero-dependency Python, you implement a reverse-mode autograd DAG, a lossless GPT-style byte-level BPE tokenizer, multi-head causal self-attention inside a Pre-LN Transformer block, and a complete training loop with cross-entropy, cosine LR warmup, gradient clipping, and decoupled AdamW. The final lessons cross from model mechanics into production AI engineering: hybrid BM25+vector RAG with deterministic evaluation harnesses, and taint-tracked prompt-injection defenses for tool-using agents alongside an L4 KV-cache + INT8 quantized inference engine.

Pairing directly with *Attention Is All You Need* (`papers/attention-is-all-you-need.md`), this chapter gives you both algorithmic depth and agent systems discipline.

**You will learn to:**

- Derive reverse-mode automatic differentiation over dynamic computation graphs, verifying every analytic derivative against central finite differences.
- Train and run a byte-level Byte-Pair Encoding tokenizer with deterministic tie-breaking, special-token handling, and lossless arbitrary-UTF-8 round-tripping.
- Construct causal masks, scaled dot-product multi-head attention, LayerNorm, GELU FFNs, residual connections, cross-entropy stability, and AdamW weight-decay optimization in pure Python.
- Accelerate autoregressive generation with incremental KV caching and INT8 per-channel quantization without distorting uncached next-token logits.
- Build hybrid BM25 + cosine RAG retrieval pipelines, schema-enforced tool-calling loops, precision/recall/faithfulness eval gates, and taint-tracked indirect prompt-injection sandboxes.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `09-01` | [Autograd Engine from Scratch](curriculum/09-ai-systems/01-autograd-from-scratch/README.md) | L2 | 75m | ✅ | Implement a dynamic reverse-mode scalar/value autograd engine (`micrograd`-style) with topological backpropagation, gradient accumulation across shared nodes, and an MLP trained from scratch. Verified analytically against finite-difference numerical gradients. |
| `09-02` | [Byte-Pair Encoding (BPE) Tokenizer from Scratch](curriculum/09-ai-systems/02-bpe-tokenizer/README.md) | L2 | 75m | ✅ | Build a GPT-style byte-level BPE tokenizer from UTF-8 byte streams with deterministic merge-pair training, regex/whitespace pre-tokenization options, and exact `decode(encode(text)) == text` fidelity. Exposes why token boundaries break arithmetic, code indentation, and prompt budgets. |
| `09-03` | [Multi-Head Causal Self-Attention & Transformer Block](curriculum/09-ai-systems/03-transformer-block/README.md) | L3 | 90m | ✅ | Implement scaled dot-product attention (`softmax(QK^T / sqrt(d_k))V`), autoregressive triangular causal masking, multi-head projection splitting/concatenation, LayerNorm, GELU MLPs, and Pre-LN residual blocks. Maps every tensor dimension cleanly with zero framework magic. |
| `09-04` | [Training Loops, AdamW & Tiny Language Model](curriculum/09-ai-systems/04-training-loops-adamw-tiny-lm/README.md) | L3 | 90m | ✅ | Assemble the full language-model training loop: log-sum-exp cross-entropy loss, global L2 gradient-norm clipping, linear-warmup cosine learning-rate decay, and decoupled AdamW optimization. Trains a character/BPE next-token model that deterministically lowers perplexity on held-out text. |
| `09-05` | [LLM Inference: KV Cache, Sampling & INT8 Quantization](curriculum/09-ai-systems/05-llm-inference-kv-cache-quantization/README.md) | L4 | 105m | ✅ | Speed up autoregressive token generation from `O(T^2)` to `O(T)` per decoding step via persistent key/value caches, paired with temperature, top-k, and top-p (nucleus) sampling. Implement symmetric per-channel INT8 weight quantization and verify logit parity against FP64 baselines. |
| `09-06` | [Deterministic Evals, RAG & Sandboxed Tool-Calling Agents](curriculum/09-ai-systems/06-deterministic-evals-rag-agents/README.md) | L3 | 75m | ✅ | Combine BM25 lexical scoring with dense vector similarity (Reciprocal Rank Fusion) for RAG, wrap model execution in strict JSON-schema tool calls, and evaluate retrieval precision/MRR/faithfulness deterministically. Turns fragile prompt tinkering into measurable systems engineering. |
| `09-07` | [AI Safety: Prompt-Injection Defenses & Sandboxed Tool Permissions](curriculum/09-ai-systems/07-ai-safety-prompt-injection-sandboxing/README.md) | L3 | 75m | ✅ | Track untrusted external data via provenance taint labels across context windows, enforce least-privilege tool-capability manifests, and require human confirmation for high-impact exfiltration or write actions. Protects agents when retrieved web pages or emails hide adversarial instructions. |

**You will build:** An autograd engine, a byte-level BPE tokenizer, a complete GPT Transformer block and training harness, a hybrid RAG + eval framework, and a taint-tracked agent permission sandbox.

<a id="ch10"></a>

<div style="break-before: page;"></div>

## Module 10 — Compilers, Interpreters & Developer Tooling

**Rust · 5 lessons (5 published, 0 planned) · ~8h00m total**

Every programming tool you rely on daily—compilers, type checkers, formatters, linters, and IDE language servers—rests on one pipeline: turning unstructured source bytes into precise source-mapped trees, validating static invariants across scopes, optimizing control-flow representations, and keeping edits fast incrementally.

Written in Rust with idiomatic enums, arenas, and pattern matching, Lesson `10-01` builds a span-tracking lexer and recursive-descent/Pratt expression parser producing a clean typed AST with synchronized syntax-error recovery. The remaining four lessons follow that same AST through a stack-based bytecode VM with closures, Hindley-Milner type inference, an SSA CFG optimizer, and a JSON-RPC Language Server + Wadler formatter.

Even if you never ship a general-purpose programming language, these same techniques power SQL parsers, config DSLs, templating engines, schema validators, and static-analysis CI bots.

**You will learn to:**

- Tokenize source text with byte-offset spans, string/number literals, and zero-panic lexical errors, then parse expressions cleanly using Pratt precedence climbing and synchronized statement recovery.
- Design compact stack-VM instruction encodings with constant pools, jump patching, call frames, and closed-over lexical upvalues.
- Implement static name resolution, bidirectional type checking, and Hindley-Milner unification with occurs checks and span-accurate error reporting.
- Lower ASTs into Static Single Assignment (SSA) control-flow graphs with dominator phi nodes and run constant folding, copy propagation, and dead-code elimination.
- Build a line-width-aware Wadler pretty-printer, AST autofix linter, and incremental stdio JSON-RPC Language Server (LSP) supporting live diagnostics and go-to-definition.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `10-01` | [Lexing, Recursive-Descent Parsing & ASTs](curriculum/10-compilers/01-lexing-pratt-parsing-ast/README.md) | L2 | 75m | ✅ | Implement a byte-span lexer and hybrid recursive-descent/Pratt parser that builds a typed AST supporting unary/binary precedence, calls, blocks, and functions. Recover cleanly after syntax errors so one missing semicolon reports multiple real issues rather than cascading noise. |
| `10-02` | [Bytecode Compiler & Stack-Based Virtual Machine](curriculum/10-compilers/02-bytecode-compiler-stack-vm/README.md) | L3 | 105m | ✅ | Compile typed ASTs into bytecode chunks with backpatched branch offsets and run them on a stack VM handling recursion, local slots, and captured closure upvalues. Bridges tree walking and register/JIT execution while exposing call-stack diagnostics. |
| `10-03` | [Static Type Checking, Scope Resolution & Type Inference](curriculum/10-compilers/03-type-checking-scope-inference/README.md) | L3 | 90m | ✅ | Build a static lexical resolver catching shadowing/capture bugs alongside a Hindley-Milner type inference engine with substitution maps and occurs-check infinite-type rejection. Emits human-readable mismatch spans before a single bytecode executes. |
| `10-04` | [Intermediate Representation (SSA) & Core Optimization Passes](curriculum/10-compilers/04-ssa-ir-optimization-passes/README.md) | L3 | 105m | ✅ | Construct basic-block control-flow graphs in Static Single Assignment (SSA) form using dominator frontiers and phi nodes, then execute constant folding, CSE, and dead-code elimination. Proves optimization safety by verifying IR interpreter output before and after every pass. |
| `10-05` | [Developer Tooling: Formatter, Linter & Incremental LSP Server](curriculum/10-compilers/05-formatter-linter-lsp/README.md) | L4 | 105m | ✅ | Build an idempotent comment-preserving Wadler formatter, a non-overlapping autofix AST linter, and an incremental JSON-RPC Language Server handling `didChange`, diagnostics, hover, and go-to-definition. Shows how modern developer UX integrates compiler front ends. |

**You will build:** A complete compiler and developer toolchain in Rust—lexer and Pratt parser, bytecode stack VM, Hindley-Milner type checker, SSA optimizer, Wadler formatter, autofix linter, and JSON-RPC LSP server.

<a id="ch11"></a>

<div style="break-before: page;"></div>

## Module 11 — Data Engineering, Columnar Storage & Streaming

**Go · 5 lessons (5 published, 0 planned) · ~8h00m total**

OLTP databases answer point lookups quickly ("what is Alice's current balance?"); analytical and streaming architectures answer aggregates and time-ordered transformations across billions of immutable events ("what was 5-minute rolling revenue per region despite late mobile retries?"). Trying to run analytics on row stores or handle out-of-order streams on bare queues collapses under I/O amplification and silent double-counting.

This completely published Go track builds the modern data stack cleanly from scratch: a mini-Parquet columnar file format with RLE/dictionary compression and zone-map pruning, a partitioned durable event broker modeled on Apache Kafka with consumer-group rebalancing, a vectorized batch execution engine, an event-time/watermark window processor, and Chandy-Lamport distributed checkpointing paired with ordered Change Data Capture.

Together, these five units explain the architectural foundations behind Apache Parquet, DuckDB, Kafka, Debezium, and Apache Flink.

**You will learn to:**

- Store data by column rather than row—cutting analytical I/O via projection, RLE/dictionary encoding, null bitmaps, and min/max zone-map row-group skipping.
- Engineer segmented partitioned commit logs with offset indexes and consumer-group coordination/rebalancing like Apache Kafka.
- Replace row-at-a-time Volcano virtual calls with CPU-cache-friendly vectorized columnar batches and selection vectors.
- Process disordered event-time streams accurately using tumbling/sliding/session windows, bounded-out-of-orderness watermarks, and allowed-lateness retractions.
- Guarantee exactly-once stateful stream processing via Chandy-Lamport checkpoint barriers combined with transactional WAL Change Data Capture.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `11-01` | [Columnar File Format (Mini Parquet: RLE, Dictionary Encoding & Pushdown)](curriculum/11-data-streaming/01-columnar-file-format-mini-parquet/README.md) | L3 | 90m | ✅ | Design a row-group columnar binary file format pairing dictionary encoding, run-length compression, and bit-packed null bitmaps with footer min/max statistics. Skips entire unneeded columns and filtered row groups without decompressing cold data. |
| `11-02` | [Partitioned Event Log & Consumer Groups (Mini Kafka)](curriculum/11-data-streaming/02-partitioned-event-log-mini-kafka/README.md) | L3 | 90m | ✅ | Build a segmented partitioned append-only log broker with sparse offset indexes, consumer-group partition assignment/rebalancing, and committed offset tracking. Illuminates how decoupled log replication sustains high-throughput multi-consumer fan-out. |
| `11-03` | [Stream Processing: Event-Time Windowing & Watermarks](curriculum/11-data-streaming/03-stream-processing-windowing-watermarks/README.md) | L4 | 105m | ✅ | Distinguish event time from processing time when handling delayed or reordered telemetry across tumbling, sliding, and session windows. Advance heuristic watermarks and handle late arrivals deterministically without silently corrupting aggregate outputs. |
| `11-04` | [Vectorized Analytical Execution & Columnar Aggregations](curriculum/11-data-streaming/04-vectorized-analytical-execution/README.md) | L3 | 90m | ✅ | Eliminate per-tuple virtual dispatch overhead from Lesson `05-05` by processing 1,024-row columnar batches using selection vectors and vectorized hash aggregations. Reveals why DuckDB and ClickHouse saturate memory bandwidth instead of branch predictors. |
| `11-05` | [Exactly-Once Checkpointing, State Backends & Change Data Capture (CDC)](curriculum/11-data-streaming/05-checkpointing-state-cdc/README.md) | L4 | 105m | ✅ | Inject Chandy-Lamport barrier markers across partitioned stream operators to snapshot consistent distributed state on local checkpoints without halting ingestion. Pair it with an ordered WAL-tailing CDC emitter matching database commit order. |

**You will build:** A mini-Parquet writer/reader, a mini-Kafka partitioned log broker, a vectorized batch execution engine, an event-time watermark windower, and a barrier-checkpointed CDC stream processor.

<a id="ch12"></a>

<div style="break-before: page;"></div>

## Module 12 — Hardware Sympathy, Lock-Free Concurrency & GPUs

**Rust · 5 lessons (5 published, 0 planned) · ~8h00m total**

When locks contend, cache lines ping-pong between CPU cores, pointer-heavy structs thrash prefetcher streams, and GPU kernels stall waiting on global HBM bandwidth rather than ALU FLOPs. High-throughput low-latency engineering requires writing software whose memory layout and synchronization model cooperate with real silicon.

This completely published Rust module dives directly into hardware sympathy: false-sharing benchmarks and cache-line-padded SPSC ring buffers, zero-copy `mmap`/vectored buffer parsers, Struct-of-Arrays (SoA) data-oriented transformations paired with SIMD reductions, a GPU roofline and tiled-matmul simulator distinguishing memory-bound vs. compute-bound regimes, and a full lock-free Vyukov MPMC queue built on explicit `Acquire`/`Release`/`Relaxed` memory orderings.

Pairing naturally with Module 03's systems units and Module 09's Transformer math, this track teaches you how to squeeze maximum throughput out of CPUs and accelerators without sacrificing memory safety.

**You will learn to:**

- Measure cache-line ping-ponging under contention and eliminate false sharing in lock-free Single-Producer Single-Consumer ring buffers.
- Parse multi-gigabyte logs with zero user-space copies using `mmap`-style abstractions, vectored I/O, and lifetime-checked streaming slices.
- Restructure Array-of-Structs (AoS) layouts into cache-line and SIMD-friendly Struct-of-Arrays (SoA) kernels for filtering and dot products.
- Model GPU SIMT warps, bank conflicts, shared-memory tiling, and arithmetic intensity via the Roofline model to break memory-bandwidth bottlenecks.
- Reason formally about happens-before semantics (`Relaxed`/`Acquire`/`Release`/`SeqCst`) to build an ABA-free Vyukov bounded lock-free MPMC queue.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `12-01` | [Lock-Free SPSC Ring Buffer & False-Sharing Benchmarks](curriculum/12-hardware-gpu/01-lockfree-spsc-false-sharing/README.md) | L3 | 90m | ✅ | Implement a lock-free SPSC ring buffer using atomic head/tail indices with `Acquire`/`Release` ordering and explicit 64-byte cache-line padding. Benchmark unpadded vs. padded contention directly to observe MESI cache-coherency traffic firsthand. |
| `12-02` | [Zero-Copy I/O, `mmap` & Streaming Binary Parsers](curriculum/12-hardware-gpu/02-zero-copy-io-mmap-parsers/README.md) | L3 | 90m | ✅ | Eliminate extra kernel-to-user buffer allocations via memory-mapped and vectored I/O abstractions combined with lifetime-borrowed Rust parsers. Handles fragmented boundary records across scattered buffer segments cleanly. |
| `12-03` | [GPU Architecture, Roofline Model & Memory-Bound vs. Compute-Bound Kernels](curriculum/12-hardware-gpu/03-gpu-architecture-roofline-model/README.md) | L4 | 105m | ✅ | Model warp execution, SIMT branch divergence, shared-memory tiling, and Roofline operational intensity (FLOPs/byte) across matrix workloads. Build an analytical kernel simulator alongside a tiled matmul demonstrating why kernel fusion transforms Transformer speed. |
| `12-04` | [Data-Oriented Design (AoS vs. SoA) & SIMD Vectorization](curriculum/12-hardware-gpu/04-data-oriented-design-simd/README.md) | L3 | 90m | ✅ | Refactor pointer-chasing Array-of-Structs collections into contiguous Struct-of-Arrays columns that saturate vector registers and hardware prefetchers. Implement aligned auto-vectorizable and portable SIMD reduction trees for scan/filter kernels. |
| `12-05` | [Memory Ordering, Atomic State Machines & Lock-Free MPMC Queues](curriculum/12-hardware-gpu/05-memory-ordering-lockfree-mpmc/README.md) | L4 | 105m | ✅ | Master weak hardware memory models (`Relaxed` vs. `Acquire`/`Release` vs. `SeqCst`) and build a bounded Vyukov MPMC queue with per-slot sequence counters. Prevents ABA corruption and lost wakeups under extreme multi-core contention. |

**You will build:** Cache-padded SPSC and Vyukov MPMC lock-free queues, zero-allocation streaming slice parsers, SoA/SIMD kernels, and a GPU warp/Roofline simulator with tiled matmul.

<a id="ch13"></a>

<div style="break-before: page;"></div>

## Module 13 — Deterministic Simulation, Verification & Reliability

**Go · 5 lessons (5 published, 0 planned) · ~7h30m total**

Production-grade distributed bugs only appear once in a thousand runs under an improbable combination of a GC pause, an asymmetric partition, a schema rollout, and a retry storm. Waiting for real production traffic or flaky sleep-based integration tests is how data-corruption bugs survive for years.

This completely published Go module arms you with the formal and simulation techniques pioneered by FoundationDB, Google (*The Tail at Scale*), and Jepsen. You build a single-process deterministic simulator with virtual clocks, seeded PRNGs, and fault injection; implement bounded-budget hedged requests and load shedding to crush `p99` fan-out latency; orchestrate safe expand-and-contract online schema migrations; write an explicit-state mini-TLA+ model checker that outputs minimal invariant counterexamples; and construct a Wing & Gong linearizability checker.

Every reliability engineering technique here feeds straight into debugging Raft (`06-05`) and verifying our L4 capstones (`16-02`–`16-05`).

**You will learn to:**

- Compress hours of faulty distributed runs into milliseconds by replacing wall clocks, network sockets, and OS scheduling with a seeded discrete-event simulation loop.
- Cut fan-out tail latency without causing retry storms using token-bucket `HedgeBudget` caps, concurrency `LoadShedder`s, and partial quorum `FanOut`.
- Migrate live database schemas with zero downtime using dual-write expand-and-contract phases, throttled backfills, and shadow-read parity verification.
- Exhaustively explore every concurrent protocol interleaving in an explicit-state model checker (`Mini TLA+`) to uncover deadlocks and safety violations before coding.
- Verify linearizability of concurrent operation histories using interval-graph backtracking and per-key decomposition as in Jepsen / Porcupine harnesses.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `13-01` | [Deterministic Simulation Testing (Seeded Fault-Injecting Network & Clock)](curriculum/13-simulation-verification/01-deterministic-simulation-testing/README.md) | L4 | 105m | ✅ | Build a discrete-event simulator with virtual time, seeded randomness, asymmetric packet drops/reordering/duplication, network partitions, and node crash/restart cycles. Turns non-deterministic distributed bugs into 100%-reproducible single-seed test cases. |
| `13-02` | [The Tail at Scale: Hedged Requests & Load Shedding](curriculum/13-simulation-verification/02-tail-at-scale/README.md) | L3 | 75m | ✅ | Implement Dean & Barroso's tail-latency defenses: `p95`-delayed hedged requests gated by proportional retry budgets, fail-fast load shedding under saturation, and partial-fan-out results. Prevents 1% backend stalls from dominating 60%+ of fan-out user requests. |
| `13-03` | [Zero-Downtime Schema Migrations (Expand-and-Contract & Dual-Write Verification)](curriculum/13-simulation-verification/03-zero-downtime-schema-migrations/README.md) | L3 | 75m | ✅ | Orchestrate multi-phase online schema migrations across rolling deployments: expand columns, enable dual writes, throttle background backfills, verify shadow-read parity, flip reads, and safely contract old schemas. Avoids table locks and old-binary crashes during deploys. |
| `13-04` | [Model Checking, State-Space Exploration & Invariant Checking (Mini TLA+)](curriculum/13-simulation-verification/04-model-checking-mini-tlaplus/README.md) | L3 | 90m | ✅ | Build a breadth-first explicit-state model checker in Go that hashes canonical state fingerprints, checks safety invariants and liveness/deadlock freedom across every action interleaving, and emits shortest counterexample traces. Catches subtle two-phase or lock-protocol races on design specs in seconds. |
| `13-05` | [Linearizability Checking & Jepsen-Style Fault Harnesses](curriculum/13-simulation-verification/05-linearizability-jepsen-harnesses/README.md) | L4 | 105m | ✅ | Implement a history recorder and Wing & Gong linearizability checker with per-key history decomposition and timestamp linearization, paired with a fault-injecting harness detecting stale reads. Separates true linearizability bugs from benign concurrent execution overlap. |

**You will build:** A deterministic network/fault simulator, a tail-latency client/shedder, a zero-downtime migration coordinator, a mini-TLA+ model checker, and a Jepsen-style linearizability checker.

<a id="ch14"></a>

<div style="break-before: page;"></div>

## Module 14 — Numerical Computing, Probability & Quantitative Engineering

**Python · 5 lessons (5 published, 0 planned) · ~6h15m total**

Floating-point numbers overflow to `NaN`, underflow silent probabilities to `0.0`, and cancel significant digits catastrophically when subtracting nearly equal values; naive queuing instincts ignore the nonlinear explosion near 100% utilization; and peeking at dashboards ruins statistical A/B conclusions. These bugs don't raise exceptions—they silently emit plausible-looking wrong numbers.

This completely published Python module builds numerical and statistical literacy from the ground up: IEEE-754 bit inspection paired with Kahan summation, Welford variance, and numerically stable Log-Sum-Exp/Softmax; discrete-event `M/M/1` and `M/M/k` simulators proving Little's Law and Erlang-C multi-server pooling; power-analyzed A/B testing with CUPED variance reduction and peeking-safe sequential tests; Monte Carlo risk estimation using antithetic, control-variate, and importance sampling; and pure-Python LU, Cholesky, Jacobi SVD, and L-BFGS optimization.

Together, these tools sharpen your intuition across capacity planning (`00-05`), neural-network training (`09-04`), and rigorous product experimentation.

**You will learn to:**

- Inspect IEEE-754 binary64 sign/exponent/mantissa fields directly and prevent catastrophic cancellation and overflow using Kahan summation, Welford's algorithm, and log-sum-exp stabilization.
- Quantify why queue latency explodes past 80% utilization via discrete-event `M/M/1` and `M/M/k` simulators validating Little's Law (`L = λW`) and server-pooling efficiency.
- Compute experiment sample sizes, evaluate Welch's t-tests with CUPED covariate variance reduction, and run alpha-spending / SPRT sequential tests free of early-peeking false positives.
- Cut Monte Carlo estimator variance by orders of magnitude using antithetic pairs, control variates, and shifted importance sampling for rare tail events.
- Implement partial-pivoted LU, Cholesky `LL^T`, symmetric Jacobi/power SVD, Conjugate Gradient, and two-loop L-BFGS optimization from scratch without NumPy.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `14-01` | [Floating-Point Survival Guide: Log-Sum-Exp & Softmax Stability](curriculum/14-numerical-quant/01-floating-point-stability/README.md) | L2 | 60m | ✅ | Decode raw IEEE-754 float64 bit representations, beat floating drift with Kahan compensated summation and Welford single-pass variance, and stabilize Log-Sum-Exp, Softmax, and binary cross-entropy. Directly protects ML training loops and financial sums from silent `NaN`s. |
| `14-02` | [Queuing Theory & Little's Law Simulator (M/M/1 & M/M/k)](curriculum/14-numerical-quant/02-queuing-theory-littles-law/README.md) | L2 | 75m | ✅ | Build discrete-event `M/M/1` and `M/M/k` queue simulators checking empirical metrics against closed-form Erlang-C and Little's Law (`L = λW`). Demonstrates why variance and utilization `ρ -> 1` collapse response times even when average CPU looks comfortable. |
| `14-03` | [Experimentation & A/B Testing Evaluator (Power, Peeking & p-Values)](curriculum/14-numerical-quant/03-ab-testing-experimentation/README.md) | L2 | 75m | ✅ | Implement sample-size power calculators, unequal-variance Welch t-tests, Benjamini-Hochberg FDR multi-testing correction, CUPED variance reduction, and always-valid sequential stopping tests. Eliminates inflated false-positive rollouts in product experimentation. |
| `14-04` | [Monte Carlo Simulation, Variance Reduction & Tail-Risk Estimation](curriculum/14-numerical-quant/04-monte-carlo-variance-reduction/README.md) | L3 | 75m | ✅ | Estimate expectations, Value-at-Risk (VaR), and Conditional VaR (Expected Shortfall) efficiently using antithetic variates, linear control variates, and exponential-tilted importance sampling. Turns slow `10^7`-sample naive simulations into tight rare-event estimators. |
| `14-05` | [Numerical Linear Algebra & Optimization (LU/Cholesky, SVD & Gradient Methods)](curriculum/14-numerical-quant/05-numerical-linalg-optimization/README.md) | L3 | 90m | ✅ | Code Gaussian elimination with partial pivoting (PA = LU), symmetric positive-definite Cholesky decomposition, Jacobi SVD with condition-number diagnostics, and CG / L-BFGS numerical optimizers in pure Python. Connects matrix conditioning directly to numerical convergence behavior. |

**You will build:** An IEEE-754 numerical library, a queuing-theory simulator, an A/B experimentation engine, a variance-reduced Monte Carlo risk simulator, and a pure-Python linear-algebra & optimization suite.

<a id="ch15"></a>

<div style="break-before: page;"></div>

## Module 15 — Browser Internals, Reactive UI & Local-First CRDTs

**Python · 5 lessons (5 published, 0 planned) · ~6h45m total**

Interactive applications face two deceptively deep consistency challenges: keeping a local user interface synchronized with derived state at 60 FPS without redundant layout work or intermediate "glitches," and merging offline edits made concurrently by multiple users without a locking central server.

This chapter builds both sides of modern client architecture from scratch in pure Python. You implement state-based Conflict-Free Replicated Data Types (G-Counter, PN-Counter, LWW-Element-Set, OR-Set) obeying join-semilattice algebraic laws; build a topological Signal/Computed/Effect reactive graph like SolidJS/Signals; implement HTML/CSS tokenizing, DOM trees, and right-to-left selector specificity matching; and execute a CSS box-model layout engine, dirty-subtree invalidation, and `16.6ms` frame-budget profiler. An L4 capstone (`15-05`) adds RGA sequence CRDTs and offline mutation-queue synchronization.

Understanding these engines turns React/Solid reactivity, browser devtools performance profiles, and Google-Docs-style collaboration from black boxes into concrete graph and lattice algorithms.

**You will learn to:**

- Design state-based CRDTs whose `merge` operation is commutative, associative, and idempotent so offline replicas converge identically regardless of message order or duplicates.
- Build a glitch-free fine-grained reactive signal graph using automatic dependency tracking, write batching, and topological diamond-graph scheduling.
- Parse HTML/CSS streams from scratch, resolve cascading rule specificity right-to-left, and compute nested CSS block/flex-style layout geometry and z-ordered paint display lists.
- Track dirty layout subtrees and measure layout/paint/script timing against a strict `16.6ms` (60 FPS) frame budget.
- Eliminate collaborative cursor interleaving with Replicated Growable Array (RGA) sequence CRDTs and causal offline sync queues.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `15-01` | [CRDTs from Scratch (G-Counter, LWW-Element-Set & Collaborative State)](curriculum/15-frontend-crdts/01-crdts-from-scratch/README.md) | L3 | 75m | ✅ | Implement Grow-Only Counters, PN-Counters, LWW-Element-Sets, and Observed-Remove Sets (`OR-Set`) verified against commutative, associative, and idempotent semilattice property tests. Resolves add-vs-remove concurrent anomalies cleanly without central coordination. |
| `15-02` | [Fine-Grained Reactive Graph (Signals & Dependency Tracking)](curriculum/15-frontend-crdts/02-fine-grained-reactive-graph/README.md) | L2 | 75m | ✅ | Construct a reactive `Signal` / `Computed` / `Effect` runtime with dynamic read tracking, cycle detection, transaction batching, and topological push-pull propagation. Eliminates diamond-dependency glitches and stale effect subscriptions. |
| `15-03` | [Browser Rendering Pipeline: Layout, Paint & Frame-Budget Profiling](curriculum/15-frontend-crdts/03-browser-rendering-pipeline/README.md) | L2 | 75m | ✅ | Implement CSS box-model layout calculation (`margin`/`border`/`padding`/`content`), dirty-subtree layout caching, z-indexed paint display lists, and frame-time profiling against `16.6ms` budgets. Makes layout thrashing and compositing bottlenecks directly measurable. |
| `15-04` | [HTML/CSS Parser, DOM Tree & Selector Matching Engine](curriculum/15-frontend-crdts/04-html-css-dom-selector-engine/README.md) | L2 | 75m | ✅ | Build a tolerant HTML tokenizer/DOM builder alongside a CSS stylesheet parser and right-to-left combinator selector matcher (`descendant`, `child`, specificity tuples, and cascade order). Reveals how browsers resolve styling rules across large DOM trees. |
| `15-05` | [Local-First Sync Engine: Offline Mutation Queue, Causal Sync & Sequence CRDTs (RGA)](curriculum/15-frontend-crdts/05-local-first-sync-sequence-crdt/README.md) | L4 | 105m | ✅ | Build a Replicated Growable Array (RGA) collaborative text CRDT paired with an offline mutation queue, Lamport-clock causal sync, optimistic rollback-free reconciliation, and safe tombstone compaction. Solves collaborative editing under prolonged offline disconnects. |

**You will build:** Convergent state-based CRDTs, a glitch-free reactive signal runtime, a CSS/DOM selector matcher, and a browser layout/paint pipeline with frame profiling.

<a id="ch16"></a>

<div style="break-before: page;"></div>

## Module 16 — Large-Scale System Design, APIs & Capstones

**Go · 5 lessons (5 published, 0 planned) · ~9h30m total**

Small isolated labs teach individual mechanisms; capstones test whether you can hold an entire multi-layer architecture in your head while every failure mode strikes at once. In real distributed platforms, consistency depends on WAL durability, Raft replication, consistent hashing, and client idempotency all interacting under failover—and an API gateway fails if hot config reloads race with in-flight rate limiters and circuit breakers.

This module is the staff-level integration summit of the curriculum in Go. Three L4 capstones (`16-02` Distributed KV Store, `16-03` Mini Distributed Search Engine, `16-05` Multi-Tenant Rate-Limited API Gateway & Edge Control Plane) plus L3 `16-04` (Distributed Job Scheduler & DAG Workflow Orchestrator with leases and fencing tokens) are published, hardened, and tested with `-race` and benchmarks. Unit `16-01` completes the track with Protobuf-style TLV wire-protocol encoding and automated backward/forward schema-compatibility linting.

Every published unit here synthesizes earlier chapters (`04-*`, `05-*`, `06-*`, `13-*`) into cohesive, multi-component systems ready for production scrutiny or architecture interviews.

**You will learn to:**

- Evolve binary wire formats across rolling fleet upgrades using TLV field tags, unknown-field preservation, and automated compatibility checking.
- Integrate consistent-hash sharding, Raft quorum replication, snapshotting, WAL crash replay, and bounded client-session deduplication inside a linearizable Distributed KV Store.
- Coordinate scatter-gather full-text queries across sharded inverted indexes using two-phase global IDF statistics, `p95` hedged fan-out, and deterministic top-k score merging.
- Orchestrate DAG workflows with priority queues, worker leases guarded by monotonically increasing fencing tokens, exponential retries, and dead-letter queues.
- Combine zero-copy lock-free `ConfigLease` control-plane reloads, HMAC/API-key auth, per-tenant token buckets, priority load shedding, circuit breaking, and redacted admin endpoints inside an HTTP API Gateway.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `16-01` | [Wire-Protocol & Schema Evolution (Backward/Forward Compatibility)](curriculum/16-system-design-capstones/01-wire-protocol-schema-evolution/README.md) | L3 | 75m | ✅ | Implement a Protobuf-style Type-Length-Value (TLV) binary encoder/decoder preserving unknown fields during rolling upgrades alongside a static schema compatibility linter. Enforces forward/backward schema invariants before breaking RPC changes reach production. |
| `16-02` | [Capstone: Distributed Key-Value Store (WAL + LSM + Consistent Hashing + Raft)](curriculum/16-system-design-capstones/02-capstone-distributed-kv-store/README.md) | L4 | 150m | ✅ | Assemble consistent-hash shard routing, Raft leader replication, atomic snapshot compaction, crash-safe WAL tail replay, and bounded client-session idempotency (`seq=0` & out-of-order history) into one fault-tolerant KV cluster. Verified under node crashes, network partitions, and cluster restarts. |
| `16-03` | [Capstone: Mini Distributed Search Engine (Inverted Index + TF-IDF + Sharding)](curriculum/16-system-design-capstones/03-capstone-distributed-search-engine/README.md) | L4 | 120m | ✅ | Build a coordinator + sharded inverted-index search cluster supporting document upserts, tombstone compaction, two-phase global IDF aggregation, deadline-bounded hedged shard RPCs, and partial-result degradation when slow shards timeout. Merges global BM25/TF-IDF top-k rankings deterministically. |
| `16-04` | [Distributed Job Scheduler & Workflow Orchestrator (Leases, DAGs & Dead-Letter Queues)](curriculum/16-system-design-capstones/04-distributed-job-scheduler-dag/README.md) | L3 | 105m | ✅ | Engineer a workflow orchestrator supporting acyclic task DAG scheduling, atomic worker leases paired with monotonic fencing tokens to reject zombie workers, configurable exponential backoff retries, and dead-letter escalation. Protects state machines against duplicate concurrent execution. |
| `16-05` | [Capstone: Multi-Tenant Rate-Limited API Gateway & Edge Control Plane](curriculum/16-system-design-capstones/05-capstone-api-gateway-control-plane/README.md) | L4 | 120m | ✅ | Combine an atomic hot-reloading control plane (`ConfigLease` pinning in-flight handlers to immutable snapshots), HMAC JWT/API-key auth with admin redaction, per-tenant token buckets, bulkhead/priority shedding, and circuit breakers. Instrumented end to end with trace IDs and latency histogram buckets. |

**You will build:** Five production-shaped Go systems—a TLV schema-evolution codec/linter, a multi-shard linearizable KV store, a hedged distributed search engine, a lease-fenced DAG orchestrator, and a multi-tenant API gateway.

<a id="ch17"></a>

<div style="break-before: page;"></div>

## Module 17 — Compression & Information Theory

**Python · 5 lessons (5 published, 0 planned) · ~6h45m total**

Every time a Parquet file shrinks a 10 GB analytics table to 600 MB, an HTTP response compresses JSON cleanly in milliseconds, or Prometheus fits millions of float64 metrics in RAM, the same underlying principle is at work: Shannon's source coding theorem splits *modeling* (predicting what comes next) from *entropy coding* (spending fewer bits on likely symbols).

This completely published Python module walks cleanly from Shannon entropy and Kraft's inequality through every major real-world compression family. You implement bit-level canonical Huffman codes, hash-chain LZ77 sliding-window matching with a mini-LZ4 frame format, integer-range Arithmetic Coding and modern Asymmetric Numeral Systems (`rANS`) breaking the 1-bit-per-symbol Huffman floor, Burrows-Wheeler block sorting + Move-to-Front + RLE0 (`mini-bzip2`), and specialized columnar/time-series codecs (Varint, ZigZag, Frame-of-Reference bit-packing, Delta-of-Delta, and Gorilla XOR floats).

These algorithms directly explain why columnar analytics (`11-01`), Git packfiles (`02-05`), and time-series metrics stores (`18-01`) achieve order-of-magnitude storage and bandwidth wins.

**You will learn to:**

- Compute Shannon entropy lower bounds, construct canonical bit-canonical Huffman trees, and enforce Kraft's inequality for instantaneous prefix-free decoding.
- Find long repeated substrings rapidly via hashed sliding windows in LZ77 and pack literal/match runs into an LZ4-inspired block format.
- Encode skewed symbol distributions arbitrarily close to fractional entropy limits using integer Arithmetic Coding and table-based `rANS` single-state renormalization.
- Transform unstructured text via reversible Burrows-Wheeler suffix-array block sorting (BWT) + Move-to-Front (MTF) + zero-run-length encoding before entropy coding.
- Compress sorted integers and noisy floating-point telemetry using ZigZag varints, Frame-of-Reference bit-packing, Delta-of-Delta timestamps, and Facebook Gorilla XOR float bit-windows.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `17-01` | [Entropy, Information Theory & Huffman Prefix Coding](curriculum/17-compression-info-theory/01-entropy-huffman-prefix-coding/README.md) | L2 | 60m | ✅ | Connect Claude Shannon's source entropy to physical bitstreams by implementing bit-level I/O, Kraft-valid prefix trees, and length-normalized canonical Huffman coding. Encodes and decodes arbitrary byte streams losslessly near optimal symbol-level bounds. |
| `17-02` | [LZ77 Sliding Window & Mini-LZ4 Compression](curriculum/17-compression-info-theory/02-lz77-sliding-window-mini-lz4/README.md) | L3 | 90m | ✅ | Build a hash-chain sliding-window LZ77 matcher handling overlapping self-referential matches alongside a fast mini-LZ4 literal+match block encoder/decoder. Demonstrates why dictionary-style backreferences dominate repetition inside logs, HTML, and source code. |
| `17-03` | [Arithmetic Coding & Asymmetric Numeral Systems (rANS)](curriculum/17-compression-info-theory/03-arithmetic-coding-rans/README.md) | L3 | 90m | ✅ | Break Huffman's 1-bit-per-symbol minimum on skewed sources by implementing integer range Arithmetic Coding with carryless scaling and modern single-state rANS coders. Explains why Zstd and modern media codecs standardize on ANS speed and ratio. |
| `17-04` | [Burrows-Wheeler Transform (BWT), Move-to-Front & Block Sorting (Mini bzip2)](curriculum/17-compression-info-theory/04-bwt-mtf-block-sorting/README.md) | L3 | 90m | ✅ | Cluster identical lexical contexts reversibly using the Burrows-Wheeler Transform (inverse LF-mapping without extra space), convert locality into small integers via Move-to-Front, and apply `RLE0` + Huffman for a complete mini-bzip2 pipeline. Shows how permutation turns context correlation into entropy gains. |
| `17-05` | [Specialized Columnar & Delta Codecs (Varint, ZigZag, Gorilla Float & Frame-of-Reference)](curriculum/17-compression-info-theory/05-columnar-delta-gorilla-codecs/README.md) | L3 | 75m | ✅ | Implement domain-tuned columnar encodings used across ClickHouse, Parquet, and Prometheus: ZigZag LEB128 varints, Frame-of-Reference bit-packing, monotonically smooth Delta-of-Delta timestamps, and Gorilla XOR leading/trailing-zero float compression. Achieves dramatic compression ratios without general-purpose sliding windows. |

**You will build:** Five lossless compression systems—canonical Huffman, mini-LZ4, Arithmetic/rANS entropy coders, mini-bzip2, and specialized Gorilla/FOR columnar codecs.

<a id="ch18"></a>

<div style="break-before: page;"></div>

## Module 18 — Production Observability, APM & Ops Tooling

**Python · 7 lessons (7 published, 0 planned) · ~7h45m total**

Operating distributed systems blindly by tailing plain `print()` output collapses the first time a regression slows down 1% of tenants or silently leaks memory over six hours. Real production observability treats telemetry as structured engineering systems built around four complementary signals—metrics, traces, logs, and continuous profiles—connected by shared context IDs and bounded by strict cardinality budgets.

Every core APM signal and ops primitive is implemented in this module: a Prometheus/PromQL metrics registry & cardinality guard (`18-01`), RED/USE dashboards & multi-window SLO burn-rate alerting (`18-02`), OpenTelemetry W3C tracing & tail sampling (`18-03`), Loki-style PII-redacted structured logs (`18-04`), Sentry-style stack fingerprinting & release health (`18-05`), continuous profiling & differential flamegraphs (`18-06`), and LaunchDarkly-style feature flags & kill switches (`18-07`).

Together with `guides/observability-stack.md` and Track `07`, these units translate day-two production operations into clean, testable code.

**You will learn to:**

- Implement time-series metric registries (Counter, Gauge, cumulative Histogram) with PromQL-style rate/quantile evaluation and cardinality guards that stop high-cardinality labels from OOMing TSDBs.
- Encode RED (Rate, Errors, Duration) and USE (Utilization, Saturation, Errors) telemetry into multi-window Google SRE SLO error-budget burn-rate alerts with grouping and anti-flapping hysteresis.
- Propagate W3C `traceparent` headers across services, reconstruct span DAG critical paths, and retain 100% of slow/error traces via tail sampling.
- Ingest PII-redacted structured JSON logs correlated by `trace_id`, index stream labels separately from compressed log chunks, and fingerprint normalized stack traces to track crash-free release health.
- Build differential flamegraph prefix trees from continuous CPU/heap stack samples to pinpoint regressed call paths cleanly across deployments, paired with hashed percentage feature flags and kill switches.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `18-01` | [Metrics, Histograms & PromQL / NRQL Queries (Prometheus & New Relic)](curriculum/18-production-observability/01-metrics-promql-nrql/README.md) | L1 | 60m | ✅ | Build a Counter, Gauge, and cumulative Bucket Histogram registry emitting Prometheus exposition data alongside a rate-reset-aware query engine and `histogram_quantile` interpolator. Enforce high-cardinality label guards before unbounded IDs exhaust memory. |
| `18-02` | [Grafana Dashboards (RED/USE) & Multi-Window SLO Burn-Rate Alerting](curriculum/18-production-observability/02-dashboards-slo-burn-rate-alerting/README.md) | L2 | 75m | ✅ | Model RED and USE dashboard contracts and evaluate multi-window SLO burn-rate rules distinguishing urgent fast-burn pages from slow-burn tickets. Add alert grouping, inhibition, and flapping suppression so on-call engineers keep signal high. |
| `18-03` | [Distributed Tracing & APM (OpenTelemetry, Jaeger, Tempo & New Relic)](curriculum/18-production-observability/03-distributed-tracing-opentelemetry-apm/README.md) | L2 | 75m | ✅ | Propagate W3C `traceparent` headers across concurrent RPC hops, reconstruct parent-child span DAGs to attribute critical-path self-time, and implement tail-based samplers retaining every slow `p99` and error trace. Pinpoints hidden serialization delays across service meshes. |
| `18-04` | [Structured Logging & Log Pipelines (Grafana Loki, ELK & New Relic Logs)](curriculum/18-production-observability/04-structured-logging-loki-pipelines/README.md) | L2 | 60m | ✅ | Build a Loki-style pipeline indexing low-cardinality stream labels separately from compressed chunks while scanning and masking secrets, tokens, and PII deterministically prior to storage. Supports `trace_id`-correlated stream filtering and log-to-metric aggregations. |
| `18-05` | [Error Tracking, Stack Fingerprinting & Release Health (Sentry & Datadog)](curriculum/18-production-observability/05-error-tracking-fingerprinting-releases/README.md) | L2 | 60m | ✅ | Normalize memory addresses, line offsets, and ephemeral IDs in raw tracebacks so duplicate errors group reliably into stable issue fingerprints. Detect regressions across release SHAs and compute crash-free session rates for automated deploy gates. |
| `18-06` | [Continuous Profiling & Differential Flamegraphs (Pyroscope & Parca)](curriculum/18-production-observability/06-continuous-profiling-flamegraph-diffs/README.md) | L3 | 75m | ✅ | Parse folded pprof/perf stack samples into prefix trees, fold recursive/noisy frames, compute total vs. self-time attribution, and build release-over-release differential flamegraphs. Exposes exact regressed functions even when total CPU shifts subtly across deep call stacks. |
| `18-07` | [Feature Flags, Progressive Rollouts & Kill Switches (LaunchDarkly & Statsig)](curriculum/18-production-observability/07-feature-flags-dynamic-config-rollouts/README.md) | L2 | 60m | ✅ | Implement a deterministic evaluation engine using salted consistent hashing over `(flag_key, user_id)` so rollouts stay sticky without cross-flag correlation. Evaluate targeting rules with safe corrupt-config fallbacks and instant operational kill switches. |

**You will build:** A complete APM/observability toolkit—Prometheus query evaluator, burn-rate alerter, OpenTelemetry tracer, Loki log pipeline, Sentry stack fingerprinter, continuous flamegraph profiler, and feature-flag rollout engine.

<a id="ch19"></a>

<div style="break-before: page;"></div>

## Module 19 — User Experience, HCI & Developer Experience

**Python · 6 lessons (6 published, 0 planned) · ~6h45m total**

Fast backends and rock-solid distributed consensus still fail users when the interface forces manual recall, hides loading state until double-submits corrupt records, drops keyboard navigation, or surfaces cryptic error codes like `E_UNKNOWN_42`. Great human-computer interaction and developer experience aren't subjective taste—they rest on measurable cognitive thresholds, deterministic state coverage, geometric target costs, and concrete diagnostic contracts.

This completely published Python module pairs quantitative HCI models directly with earlier curriculum foundations (`15-02` reactive graphs, `15-03` frame-budget profilers, `15-04` DOM/CSS engines, and `14-03` A/B power analysis). You evaluate interfaces against Nielsen's `100ms`/`1s`/`10s` perceived-performance response bands, model movement and decision latency using Fitts's and Hick's laws, enforce exhaustive empty/loading/partial/error state machines, audit WCAG contrast and ARIA semantics over DOM trees, lint API/CLI error catalogs for actionable what/why/how-to-fix clarity, and extract funnel conversion and rage-click struggle signals from interaction logs.

Together, these units turn "good UX/DX" from vague design critiques into repeatable engineering checks that run in CI alongside unit tests.

**You will learn to:**

- Classify user interactions into `100ms` (instant), `1s` (flow), and `10s` (progress) perceived-latency bands and choose optimistic updates, skeletons, or prefetch budgets accordingly.
- Apply Fitts's Law target geometry, Hick's Law choice complexity, and working-memory chunking limits (`7±2`) systematically to layout trees.
- Guarantee every UI screen explicitly models empty, loading, partial, error, and double-submit-safe in-flight states using reversible undo over modal confirmations.
- Audit HTML/CSS DOM trees automatically for WCAG AA color contrast, focus visibility, keyboard tab/Escape navigation, and valid ARIA semantics.
- Score CLI and API diagnostics for actionable specificity alongside usability telemetry pipelines detecting rage clicks, backtracking funnels, and A/B-verified latency improvements.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `19-01` | [Latency Thresholds & Perceived Performance (100ms / 1s / 10s)](curriculum/19-ux-hci/01-latency-thresholds-perceived-performance/README.md) | L2 | 75m | ✅ | Score rendered UI critical paths against human response-time bands (`0.1s` instant, `1.0s` continuous flow, `10s` attention limit) and extend Track 15's frame profiler. Automatically recommends the lightest technique—optimistic updates, skeleton placeholders, or prefetching—to stay within budget. |
| `19-02` | [Interaction Laws: Fitts's Law, Hick's Law & Working Memory](curriculum/19-ux-hci/02-fitts-hick-interaction-laws/README.md) | L2 | 60m | ✅ | Analyze Track 15's computed box geometry with Fitts's index-of-difficulty formula and measure choice overload via Hick's logarithmic decision model. Flags recall-heavy unlabelled controls and oversized flat menus exceeding human working-memory bounds. |
| `19-03` | [Complete UI State Coverage: Empty, Loading, Partial & Error States](curriculum/19-ux-hci/03-ui-state-completeness/README.md) | L2 | 60m | ✅ | Model all five mandatory screen lifecycle states over a reactive state machine enforcing deterministic progress visibility, disabled duplicate submissions, and preserved form input on failure. Verifies optimistic undo behavior instead of fatiguing modal dialogs. |
| `19-04` | [Accessibility Audit: Contrast, Keyboard Navigation & ARIA](curriculum/19-ux-hci/04-accessibility-audit/README.md) | L3 | 75m | ✅ | Traverse Track 15 HTML/CSS DOM trees to compute WCAG luminance contrast ratios, verify tab order and visible focus indicators, and validate Escape-key overlay dismissal. Flags redundant ARIA roles, missing live regions, and color-only status encoding with concrete remediation advice. |
| `19-05` | [Developer Experience: Actionable Errors, CLI & API Diagnostics](curriculum/19-ux-hci/05-dx-error-message-linter/README.md) | L2 | 60m | ✅ | Build a DX linter auditing CLI flags, exit codes, and HTTP API errors against consistent naming, least-astonishment defaults, and structured *what / why / how-to-fix* diagnostic templates. Automatically suggests concrete rewrites for opaque error codes and raw traceback dumps. |
| `19-06` | [Usability Instrumentation: Funnels, Rage Clicks & Task Analytics](curriculum/19-ux-hci/06-usability-instrumentation/README.md) | L3 | 75m | ✅ | Process client interaction event streams into conversion funnels and completion-time distributions while accurately flagging rage clicks, dead-element clicks, and navigation backtracking. Pairs struggle metrics with `14-03` statistical power checks to validate UX changes quantitatively. |

**You will build:** Analyzers and auditors for perceived-performance budgets, Fitts/Hick layout scoring, exhaustive UI state machines, WCAG/ARIA accessibility, actionable DX diagnostics, and usability-funnel analytics.

<a id="ch20"></a>

<div style="break-before: page;"></div>

## Module 20 — Coding with AI Agents & Agentic Workflows

**Python · 6 lessons (6 published, 0 planned) · ~8h15m total**

Modern software engineering pairs human architectural judgment with autonomous AI coding agents that search codebases, propose plans, edit files, invoke CLI/MCP tools, and verify changes against test suites. Treating an agent like magic autocomplete—dumping vague prompts over half a repository without sandboxes, rules, or verification gates—produces brittle diffs, silent security hazards, hallucinated symbols, and endless token burn.

This module extracts the enduring, tool-agnostic engineering principles behind effective AI-assisted development—applicable whether you drive **Antigravity**, Claude Code, Codex, Cursor, or custom harnesses. Using **Antigravity** as a concrete running example throughout (`AGENTS.md` / scoped rules, `edit_file` exact-target patching, Plan/Execute phase handbacks, `SKILL.md` progressive disclosure, lazy MCP loading, and worktree-isolated subagents), you build the core control-plane mechanisms yourself in clean, dependency-free Python: context engineering, sandboxing, Plan-Execute state machines, customization engines, multi-agent sharding, and statistical evaluation harnesses.

Because every unit implements real harnesses and validators rather than shallow prompt templates, you finish able to design reliable agentic workflows for teams, catch subtle failure modes early, and govern cost and quality quantitatively.

**You will learn to:**

- Layer hierarchical repo rules (`AGENTS.md` + path-scoped rules), rank and slice code excerpts within strict token budgets, and audit task briefs for missing acceptance criteria.
- Enforce strict typed tool schemas, symlink-safe workspace path confinement, atomic multi-target file patching, shell risk classification, and tamper-evident audit logs.
- Structure work cleanly across read-only Plan exploration and verified Execution loops with deterministic edit-test gates, scope-drift detection, and thrashing handbacks.
- Package reusable workflows via progressive-disclosure `SKILL.md` triggers, lazy-loaded MCP tool registries, and short-circuiting pre/post-tool guardrail hooks.
- Coordinate parallel subagents safely across shared workspaces vs. isolated Git worktrees, merge line-range diffs without silent overwrites, and evaluate agents using `pass@k`, `pass^k`, PR diff audits, and model routing.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `20-01` | [Agentic Coding Loop, Context Engineering & Repo Rules (AGENTS.md)](curriculum/20-agentic-coding/01-context-engineering-repo-rules/README.md) | L1 | 60m | ✅ | Implement hierarchical instruction merging (`global < workspace < scoped` rules like `AGENTS.md` and glob-matched workspace rules) alongside relevance-ranked line-range context packing under strict token caps. Includes an ambiguity auditor ensuring prompts specify target paths, constraints, and verifiable acceptance checks. |
| `20-02` | [Tool Calling, Structured Editing & Safe Execution Sandboxes](curriculum/20-agentic-coding/02-tool-calling-editing-sandboxes/README.md) | L2 | 75m | ✅ | Build strict typed tool-schema validation, `realpath`-verified workspace path confinement with secret-path blocks, and atomic exact-target multi-edit file patching matching Antigravity's `edit_file` semantics. Pairs a command risk classifier (`ALLOW`/`REQUIRE_APPROVAL`/`DENY`) with an append-only execution transcript. |
| `20-03` | [Plan-Execute Workflows, Spec-Driven Loops & Automated Verification Gates](curriculum/20-agentic-coding/03-plan-execute-verification-loops/README.md) | L2 | 75m | ✅ | Construct a phase-gated Plan/Execute orchestrator enforcing read-only exploration before approved execution, explicit edit-test-lint verification gates, and scope-drift checks. Detects repeat-failure thrashing automatically and produces structured handback reports returning control to a planning phase. |
| `20-04` | [Skills, MCP Tools & Reusable Agent Customizations](curriculum/20-agentic-coding/04-skills-mcp-customizations/README.md) | L3 | 90m | ✅ | Implement progressive-disclosure `SKILL.md` frontmatter discovery (`builtin < plugin < user < workspace`), lazy-loaded MCP tool schema registration that keeps idle context small, and ordered pre/post guardrail hooks supporting argument rewrites and blocking. Demonstrates how to extend agents modularly without blowing prompt budgets. |
| `20-05` | [Multi-Agent Delegation, Git Worktrees & Parallel Task Sharding](curriculum/20-agentic-coding/05-multi-agent-worktrees-sharding/README.md) | L3 | 90m | ✅ | Schedule parallel subagent task DAGs verifying disjoint file ownership on shared checkouts vs. isolated Git worktrees/branches for overlapping writers. Allocates fresh worker briefs and token budgets cleanly, catches line-range patch conflicts, and gates landing behind independent reviewer sign-off. |
| `20-06` | [Agentic Eval Harnesses, Code Review Automation & Cost/Quality Governance](curriculum/20-agentic-coding/06-agentic-evals-review-governance/README.md) | L4 | 105m | ✅ | Build a multi-trial evaluation engine computing unbiased `pass@k`, strict `pass^k` consistency, cost, and latency regressions alongside an automated diff reviewer flagging deleted tests, hallucinated imports, secret leaks, and scope drift. Combines metrics with a budget-aware planner/executor model router. |

**You will build:** Six production-grounded agentic engineering systems—a hierarchical rule/context packer, a sandboxed atomic tool harness, a Plan-Execute verification controller, a Skills/MCP/hook engine, a worktree-aware multi-agent scheduler, and a `pass@k`/`pass^k` governance harness.

---

*Single source of truth: `curriculum/lesson_plan.json`. Start with `./learn doctor`, then `./learn start 00-01`. Build every piece from first principles, run the tests under faults, and verify every invariant.*
