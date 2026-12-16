# Software Engineering Mastery — The Book

> **Build from first principles. Master systems, scale, and craft.**

This is a one-page-per-module tour of the whole curriculum: 19 modules (tracks), 110 lessons (units), about 153 hours of reading-and-building. Each chapter tells you what the module teaches, what you will be able to do, every lesson in order, and what you will have built by the end. For the lessons themselves, follow the links — every chapter is paired with a hands-on exercise verified by an automated test suite.

## How to use this book

- **Read in order, or dip in.** Chapters are ordered foundations → systems → scale. [PATH_SEQUENTIAL.md](PATH_SEQUENTIAL.md) interleaves them into one end-to-end path; [PATH_BY_LEVEL.md](PATH_BY_LEVEL.md) regroups by difficulty (L1 Foundations → L4 Staff/Principal); [PATH_PAPERS.md](PATH_PAPERS.md) pairs 30 landmark papers with lessons.
- **Levels:** L1 = fundamentals · L2 = builder · L3 = systems engineer · L4 = staff/principal.
- **Status:** ✅ published & tested (79 lessons) · 🗓 planned (31) — syllabus is fixed in `curriculum/lesson_plan.json`; planned chapters describe the target, not yet available, lesson.
- **Each lesson:** ~60–150 min. Read the lesson README, implement the starter in `./learn start <id>`, verify with `./learn test <id>`, and use `./learn hint <id> --level 1|2|3` when stuck.
- **Languages:** Python (foundations, algorithms, security, AI), Go (networking, storage, distributed, cloud), Rust (systems, compilers, hardware) — chosen per module to match its subject.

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

---

<a id="ch00"></a>

<div style="break-before: page;"></div>

## Module 00 — Software Craftsmanship & Engineering Foundations

**Python · 6 lessons (6 published, 0 planned) · ~6h15m total**

Every other module assumes you can write code other engineers can test, debug, and change. This chapter is about that craft: small modules with explicit contracts, tests that prove behaviour rather than mock internals, and a systematic way to find bugs instead of guessing. It ends with the quantitative habit — estimating latency, throughput, and storage before you build — that separates guesswork from engineering.

**You will learn to:**

- Design clean Python APIs: narrow interfaces, dependency injection, explicit errors, invalid states unrepresentable.
- Test properly: deterministic unit tests, property-based invariant/fuzz testing, and characterization tests for legacy code.
- Debug systematically with structured logs and correlation IDs; reason about concurrency, backpressure, and capacity.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `00-01` | [Clean Code, Modularity & API Design](curriculum/00-foundations/01-clean-code-api-design/README.md) | L1 | 60m | ✅ | Design cohesive Python modules with clear boundary contracts, explicit error models, and composable interfaces. |
| `00-02` | [Testing Mastery: Unit, Property-Based & Fuzzing](curriculum/00-foundations/02-testing-mastery-property-fuzz/README.md) | L1 | 60m | ✅ | Build deterministic unit suites, stateful property-based invariants, and coverage-guided fuzz harnesses in pure Python. |
| `00-03` | [Debugging, Logging & Root-Cause Analysis](curriculum/00-foundations/03-debugging-logging-rca/README.md) | L1 | 60m | ✅ | Apply structured logging, correlation IDs, and systematic hypothesis-driven debugging to isolate root causes rapidly. |
| `00-04` | [Concurrency: Bounded Queue & Worker Pool](curriculum/00-foundations/04-concurrency-primitives/README.md) | L2 | 60m | ✅ | Build a thread-safe BoundedQueue with condition variables and backpressure, plus a deadlock-free WorkerPool with TaskFuture. |
| `00-05` | [Back-of-the-Envelope Estimation — Jeff Dean's Numbers](curriculum/00-foundations/05-back-of-the-envelope-estimation/README.md) | L2 | 60m | ✅ | Model latency, throughput, storage, and memory budgets quantitatively using hardware latency numbers and Little's Law. |
| `00-06` | [Reading & Refactoring Legacy Codebases — Characterization Tests & Seams](curriculum/00-foundations/06-refactoring-legacy-codebases/README.md) | L2 | 75m | ✅ | Safely evolve untested legacy code by introducing seams, writing characterization tests, and decomposing monoliths incrementally. |

**You will build:** A clean order-processing service, a bounded queue + worker pool, a capacity calculator, and a safely refactored legacy billing script.

<a id="ch01"></a>

<div style="break-before: page;"></div>

## Module 01 — Algorithms & Practical Data Structures

**Python · 7 lessons (7 published, 0 planned) · ~8h15m total**

Data structures are not exam topics here; they are the working parts inside every database, cache, search engine, and scheduler you will build later. You will learn why contiguous memory and cache locality beat pointer-chasing, how open addressing really works, and when an approximate answer (Bloom filter) is better than an exact one.

**You will learn to:**

- Prove amortized bounds and build cache-aware dynamic arrays, Robin Hood hash tables, and indexed heaps.
- Solve graphs: topological order, cycle/SCC diagnostics, Dijkstra and A*.
- Build search and diff: Myers diff, tries + inverted indexes with BM25, and Bloom/Count-Min/HyperLogLog sketches.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `01-01` | [Complexity, Amortization & Memory Layout](curriculum/01-algorithms/01-complexity-amortization-memory-layout/README.md) | L1 | 60m | ✅ | Analyze amortized complexity via potential functions and measure how contiguous memory layout beats pointer-heavy structures. |
| `01-02` | [Hash Tables & Robin Hood Hashing](curriculum/01-algorithms/02-robin-hood-hashing/README.md) | L1 | 60m | ✅ | Build an open-addressing hash map with Robin Hood probing, backward-shift deletion, and dynamic resizing. |
| `01-03` | [Trees, Heaps & Priority Queues](curriculum/01-algorithms/03-trees-heaps-priority-queues/README.md) | L1 | 60m | ✅ | Implement cache-friendly d-ary heaps, indexed priority queues with decrease-key, and balanced ordered trees. |
| `01-04` | [Graphs, Shortest Paths & Dependency Resolution](curriculum/01-algorithms/04-graphs-shortest-paths-dag/README.md) | L2 | 75m | ✅ | Master topological sorting, cycle diagnostics, Tarjan strongly connected components, and Dijkstra/A* shortest paths. |
| `01-05` | [Dynamic Programming & Myers Diff Algorithm](curriculum/01-algorithms/05-dp-myers-diff/README.md) | L2 | 75m | ✅ | Formulate sequence alignment with DP and implement Eugene Myers' O(ND) shortest-edit-script diff algorithm. |
| `01-06` | [Tries, Inverted Indexes & Full-Text Search](curriculum/01-algorithms/06-tries-inverted-indexes/README.md) | L2 | 75m | ✅ | Build a radix trie for prefix autocomplete and a compressed postings-list inverted index with BM25 ranking. |
| `01-07` | [Probabilistic Data Structures: Bloom Filter, CMS & HLL](curriculum/01-algorithms/07-probabilistic-data-structures/README.md) | L3 | 90m | ✅ | Trade exactness for sub-linear memory with Bloom filters, Count-Min Sketch frequency estimators, and HyperLogLog cardinality counters. |

**You will build:** A hash map validated against Python's dict, a dependency resolver, a Myers diff engine, and a full-text search index.

<a id="ch02"></a>

<div style="break-before: page;"></div>

## Module 02 — Version Control & Engineering Workflow

**Python · 5 lessons (5 published, 0 planned) · ~5h45m total**

Git stops being magic once you build it: content-addressed blobs, trees, and commits whose hashes match real Git. From there the chapter climbs through history surgery (rebase, bisect, recovery), release engineering, and the build systems that decide what actually runs in production. The through-line: history and builds are data structures too — DAGs and content hashes.

**You will learn to:**

- Implement a binary-compatible mini-Git object store, then merge-base, cherry-pick, rebase, reflog, and bisect over it.
- Automate releases: SemVer from commit history, changelogs, merge queues, and provenance checksums.
- Build a content-addressed incremental build runner (mini-Bazel) and Git-style packfiles with three-way merge.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `02-01` | [Git Internals from Scratch](curriculum/02-version-control/01-git-internals/README.md) | L1 | 60m | ✅ | Implement a working mini-Git object store (blobs, trees, commits) binary-compatible with real Git. |
| `02-02` | [Branching, Rebasing, Bisect & History Recovery](curriculum/02-version-control/02-branching-rebasing-bisect/README.md) | L1 | 60m | ✅ | Master Git DAG operations programmatically: lowest common ancestors, cherry-picking, interactive rebase planning, and automated bisect. |
| `02-03` | [Code Review, CI Pipelines & Release Engineering](curriculum/02-version-control/03-code-review-ci-release/README.md) | L2 | 60m | ✅ | Build deterministic CI validation, semantic-version release automation, and merge-queue conflict detection. |
| `02-04` | [Content-Addressed Incremental Build Runner — Mini Bazel / Make](curriculum/02-version-control/04-incremental-build-runner/README.md) | L2 | 75m | ✅ | Build a hermetic, content-addressed build runner that caches action outputs by input and toolchain digests. |
| `02-05` | [Packfiles, Delta Compression & Three-Way Merge Engine](curriculum/02-version-control/05-packfiles-delta-three-way-merge/README.md) | L3 | 90m | ✅ | Implement Git-style delta encoding, packfile indexing, and a conflict-annotating three-way merge engine. |

**You will build:** Mini-Git, a CI/release orchestrator, a hermetic cached build runner, and a delta packer + three-way merger.

<a id="ch03"></a>

<div style="break-before: page;"></div>

## Module 03 — Computer Systems, OS & Performance Engineering

**Rust · 6 lessons (3 published, 3 planned) · ~8h15m total**

This is the chapter where Python/Go abstractions come off and you touch the machine: bits, alignment, processes, file descriptors, and the kernel interfaces underneath every server. Written in Rust, it makes ownership and bounds-checking concrete — then goes further into async runtimes, cache behaviour, allocators, and production forensics with flamegraphs.

**You will learn to:**

- Encode binary formats safely: endianness, padding, varints, zero-copy readers with overflow checks.
- Build a Unix shell: fork/exec, pipelines, redirection, job control, and signals.
- See inside running systems: event loops, CPU-cache profiling, arena/slab allocators and GC, FD-leak and deadlock forensics.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `03-01` | [Bits, Memory, Pointers & Binary Serialization](curriculum/03-systems-os/01-bits-memory-binary-serialization/README.md) | L1 | 60m | ✅ | Master endianness, struct alignment/padding, varint encoding, and zero-allocation binary wire codecs in Rust. |
| `03-02` | [Processes, Virtual Memory & Unix Shell from Scratch](curriculum/03-systems-os/02-unix-shell-from-scratch/README.md) | L2 | 90m | ✅ | Build a POSIX-style shell supporting pipelines, file-descriptor redirections, process groups, and signal handling. |
| `03-03` | Event Loops, Non-Blocking I/O & Async Runtimes | L3 | 90m | 🗓 | Build a single-threaded reactor and cooperative Future executor from scratch on top of non-blocking OS I/O. |
| `03-04` | CPU Caches, Profiling & 10x Performance Optimization | L3 | 90m | 🗓 | Eliminate cache misses, branch mispredictions, and heap allocations to achieve order-of-magnitude speedups on data kernels. |
| `03-05` | Memory Allocators & Garbage Collection | L3 | 90m | 🗓 | Implement both a manual arena/free-list slab allocator and a tri-color mark-sweep garbage collector over a simulated heap. |
| `03-06` | [Linux & Production Forensics — FD Leaks, Thread Dumps & Flamegraphs](curriculum/03-systems-os/06-linux-production-forensics/README.md) | L2 | 75m | ✅ | Build diagnostic tooling to fold stack samples into flamegraphs, detect file-descriptor leaks, and pinpoint lock contention. |

**You will build:** A binary wire codec, a working shell, and a forensic analyzer that turns stack samples into flamegraphs and leak reports.

<a id="ch04"></a>

<div style="break-before: page;"></div>

## Module 04 — Networking & Web Internals

**Go · 6 lessons (6 published, 0 planned) · ~8h15m total**

Networks fail in byte-stream ways: partial reads, coalesced writes, slow peers, and packets that arrive out of order. This chapter builds the protocols you normally consume from libraries — framing, HTTP/1.1, DNS, HTTP/2 — from raw sockets, so their failure modes become design choices rather than surprises. It ends by inventing a reliable transport over UDP.

**You will learn to:**

- Master TCP's byte stream: length-prefixed framing, deadlines, half-close, and UDP multiplexing.
- Implement HTTP/1.1 and HTTP/2 from scratch (keep-alive, multiplexing, flow control) plus a DNS wire codec and resolver.
- Run traffic safely: an L7 load balancer with health checks and token-bucket rate limiting, and AIMD congestion control.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `04-01` | [Sockets, TCP/UDP & Length-Prefixed Framing](curriculum/04-networking/01-sockets-tcp-udp-framing/README.md) | L1 | 60m | ✅ | Overcome TCP's byte-stream semantics with length-prefixed framing, partial-read handling, timeouts, and UDP datagram multiplexers. |
| `04-02` | [HTTP/1.1 Server from Raw Sockets](curriculum/04-networking/02-http-from-sockets/README.md) | L2 | 90m | ✅ | Build an HTTP/1.1 server directly on TCP net.Listener with request parsing, routing (404/405), Content-Length bodies, and keep-alive. |
| `04-03` | [DNS Packet Parser & Resolver Client](curriculum/04-networking/03-dns-packet-parser-resolver/README.md) | L2 | 75m | ✅ | Encode and decode RFC 1035 DNS wire packets including label compression pointers, and build a caching iterative/recursive resolver. |
| `04-04` | [L7 Load Balancer & Token-Bucket Rate Limiter](curriculum/04-networking/04-l7-load-balancer-rate-limiter/README.md) | L3 | 90m | ✅ | Build a reverse proxy with active/passive health checks, power-of-two-choices balancing, and per-tenant token-bucket rate limiting. |
| `04-05` | [HTTP/2 Framing, Multiplexing & Flow Control](curriculum/04-networking/05-http2-framing-multiplexing/README.md) | L3 | 90m | ✅ | Eliminate HTTP/1.1 head-of-line blocking by implementing HTTP/2 binary frames, stream multiplexing, and window-based flow control. |
| `04-06` | [Reliable Transport over UDP — Congestion Control & ARQ](curriculum/04-networking/06-reliable-transport-over-udp/README.md) | L3 | 90m | ✅ | Build a reliable, ordered, congestion-controlled transport protocol over lossy packet channels using selective ACKs and RTT estimation. |

**You will build:** A framed RPC codec, a raw-socket HTTP server, a DNS resolver, a load balancer/rate limiter, and a reliable UDP transport.

<a id="ch05"></a>

<div style="break-before: page;"></div>

## Module 05 — Storage Systems & Databases

**Go · 7 lessons (7 published, 0 planned) · ~11h15m total**

Databases stop being black boxes the moment you write one. Starting from a crash-safe write-ahead log, you build the two great storage architectures — LSM-trees and B+trees — then the query engine above them and the transactions that make concurrent access correct. Every later module (replication, Raft, capstones) reuses these pieces.

**You will learn to:**

- Guarantee durability: CRC-checked WAL records, fsync, and torn-write recovery; then a Bitcask KV store with compaction.
- Build both index families: LSM-tree (memtable, SSTables, Bloom filters, leveled compaction) and disk-backed B+tree with a buffer pool.
- Execute and protect queries: a Volcano iterator engine, MVCC snapshot isolation/SSI, and cost-based SQL/index tuning.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `05-01` | [Crash-Safe Write-Ahead Log (WAL)](curriculum/05-storage-systems/01-write-ahead-log/README.md) | L2 | 75m | ✅ | Build an append-only Write-Ahead Log with CRC32 checksums, fsync durability, and torn-write tail recovery. |
| `05-02` | [Bitcask Key-Value Store with Compaction](curriculum/05-storage-systems/02-bitcask-kv/README.md) | L2 | 90m | ✅ | Build a persistent, crash-safe Bitcask key-value engine with an in-memory KeyDir, tombstones, and atomic log compaction. |
| `05-03` | [LSM-Trees, Memtables & SSTables](curriculum/05-storage-systems/03-lsm-trees-memtables-sstables/README.md) | L3 | 105m | ✅ | Build a sorted Log-Structured Merge-Tree engine with a skiplist memtable, immutable SSTables, sparse indexes, and leveled compaction. |
| `05-04` | [Disk-Backed B+Tree Index](curriculum/05-storage-systems/04-disk-backed-bplustree/README.md) | L3 | 120m | ✅ | Implement a fixed-size slotted-page B+Tree with a buffer pool manager, node splits/merges, and sibling leaf range scans. |
| `05-05` | [Volcano Query Execution Engine](curriculum/05-storage-systems/05-volcano-query-execution-engine/README.md) | L3 | 90m | ✅ | Build a pull-based Volcano iterator execution engine supporting scans, predicates, projections, hash joins, and external sort-merge. |
| `05-06` | [Transactions, ACID & Snapshot Isolation (MVCC)](curriculum/05-storage-systems/06-transactions-acid-mvcc/README.md) | L4 | 120m | ✅ | Implement Multi-Version Concurrency Control with timestamp-ordered version chains, Snapshot Isolation, and Serializable SSI conflict detection. |
| `05-07` | [SQL Mastery, Composite Indexes & Query Plan Optimization](curriculum/05-storage-systems/07-sql-mastery-query-optimization/README.md) | L2 | 75m | ✅ | Analyze query selectivity, composite B-Tree index column order, covering indexes, and cost-based join ordering using a realistic query planner. |

**You will build:** A durable KV engine in three architectures, a query execution engine, and a transactional MVCC store.

<a id="ch06"></a>

<div style="break-before: page;"></div>

## Module 06 — Distributed Systems

**Go · 6 lessons (6 published, 0 planned) · ~9h00m total**

One machine can pretend failures don't happen; a network cannot. This chapter is the core of the whole curriculum: coping with partial failure, knowing what 'happened first' means without a global clock, placing data so nodes can come and go, replicating it under partitions, and agreeing on one history via Raft. The final lesson confronts atomicity across services.

**You will learn to:**

- Survive partial failure: jittered retries, circuit breakers, retry budgets, and idempotency keys.
- Order events without shared clocks: Lamport/vector clocks and causal stores; partition with consistent hashing and virtual nodes.
- Replicate and agree: Dynamo quorums with hinted handoff/read-repair, Raft consensus (incl. the Figure 8 rule), and 2PC vs. outbox/saga.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `06-01` | [Failure Modes, Retries, Circuit Breakers & Idempotency](curriculum/06-distributed-systems/01-resilient-rpcs-idempotency/README.md) | L2 | 75m | ✅ | Tame partial failures with bounded exponential-backoff jitter, circuit breakers, retry budgets, and server-side idempotency keys. |
| `06-02` | [Logical Clocks, Causality & Vector Clocks](curriculum/06-distributed-systems/02-logical-vector-clocks/README.md) | L3 | 75m | ✅ | Build Lamport timestamps, vector clocks, and a Dynamo-style causal key-value store that detects and reconciles concurrent sibling writes. |
| `06-03` | [Partitioning & Consistent Hashing](curriculum/06-distributed-systems/03-consistent-hashing/README.md) | L3 | 75m | ✅ | Build a consistent hash ring with virtual nodes, minimal key churn on topology changes, and distinct-node replication lists. |
| `06-04` | [Replication: Leader-Follower & Dynamo Quorums](curriculum/06-distributed-systems/04-replication-quorums/README.md) | L3 | 90m | ✅ | Implement tunable W + R > N Dynamo quorums with sloppy quorums, hinted handoff, read repair, and anti-entropy Merkle sync. |
| `06-05` | [Consensus: Raft Leader Election & Log Replication](curriculum/06-distributed-systems/05-raft-consensus/README.md) | L4 | 120m | ✅ | Implement a deterministic Raft consensus state machine with leader election, log conflict repair, and the Figure 8 safety invariant. |
| `06-06` | [Distributed Transactions (2PC) & Outbox Pattern](curriculum/06-distributed-systems/06-distributed-transactions-2pc-outbox/README.md) | L4 | 105m | ✅ | Implement a WAL-backed Two-Phase Commit coordinator/participant protocol alongside the transactional Outbox + Saga compensation pattern. |

**You will build:** A resilient RPC layer, a consistent-hash ring, a quorum-replicated KV cluster, a Raft state machine, and a crash-recoverable 2PC/outbox system.

<a id="ch07"></a>

<div style="break-before: page;"></div>

## Module 07 — Cloud Deployments, Containers & SRE

**Go · 5 lessons (4 published, 1 planned) · ~7h00m total**

Code that runs on your laptop is a demo; code that survives production is a system. This chapter pulls back the curtain on containers and Kubernetes — namespaces, cgroups, reconciliation loops — then covers declarative infrastructure, canary rollouts, and the observability (metrics, logs, traces, SLOs) without which outages are undetectable. Chaos engineering closes the loop.

**You will learn to:**

- Explain containers from first principles: namespaces, cgroups, union filesystems, OCI layers, multi-stage builds.
- Think in control loops: Kubernetes reconciliation, workqueues, readiness gates, disruption budgets, IaC diff/apply and drift.
- Operate what you ship: SLO burn-rate alerting with metrics/logs/traces, and blast-radius-bounded chaos experiments.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `07-01` | [Containers from Scratch & Multi-Stage Dockerfiles](curriculum/07-cloud-sre/01-containers-from-scratch/README.md) | L2 | 75m | ✅ | Demystify Linux namespaces, cgroups, union filesystems, and OCI image layers by building a mini container-layer unpacker and isolation runner. |
| `07-02` | [Kubernetes Control Loops & Production Manifests](curriculum/07-cloud-sre/02-kubernetes-control-loops/README.md) | L2 | 90m | ✅ | Implement level-triggered reconciliation loops with workqueues, owner references, readiness gates, and Pod Disruption Budgets. |
| `07-03` | [Declarative IaC Diff/Apply & Canary Rollouts](curriculum/07-cloud-sre/03-declarative-iac-canary-rollouts/README.md) | L3 | 90m | ✅ | Build a Terraform-style state-graph planner/applier with drift detection and an automated progressive canary controller. |
| `07-04` | [Observability: Metrics, Structured Logs & Tracing](curriculum/07-cloud-sre/04-observability-metrics-logs-tracing/README.md) | L3 | 75m | ✅ | Implement counters, HDR/bucket histograms, W3C TraceContext distributed tracing, and multi-window SLO burn-rate alerts. |
| `07-05` | Chaos Engineering & Cascading Failure Recovery | L4 | 90m | 🗓 | Design blast-radius-bounded chaos experiments and defend distributed services against metastable retry storms and gray failures. |

**You will build:** A mini container runner, a Kubernetes-style control loop, an IaC planner/applier with canary controller, and an observability stack.

<a id="ch08"></a>

<div style="break-before: page;"></div>

## Module 08 — Cryptography & Security

**Python · 8 lessons (4 published, 4 planned) · ~10h30m total**

Security failures are usually engineering failures with mathematical consequences: a non-constant-time compare, CBC without authentication, a JWT that accepts the wrong algorithm. This chapter builds the primitives correctly, then attacks them — padding oracles are implemented, not just described — before scaling up to TLS, OAuth/Zanzibar authorization, web exploitation/defence, and privacy.

**You will learn to:**

- Build primitives correctly: HMAC, salted password KDFs, AEAD, Diffie-Hellman, Schnorr signatures, Merkle proofs.
- Break them on purpose: padding-oracle decryption, timing attacks, SQLi/SSRF/XSS — then the defences that actually work.
- Scale trust: TLS 1.3/PKI chains, OAuth2 PKCE and JWT pitfalls, Zanzibar-style ReBAC, STRIDE threat modelling, differential privacy.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `08-01` | [Hashing, HMAC, Constant-Time & Password KDFs](curriculum/08-cryptography-security/01-hashing-hmac-kdf/README.md) | L1 | 60m | ✅ | Implement constant-time comparison, RFC 2104 HMAC-SHA256 from raw SHA-256, salted PBKDF2 password hashing, and signed expiring tokens. |
| `08-02` | [Symmetric Encryption, Padding Oracles & AEAD](curriculum/08-cryptography-security/02-symmetric-aead/README.md) | L2 | 90m | ✅ | Implement PKCS#7, CBC mode, a working padding-oracle decryption attack, RFC 8439 ChaCha20, and Encrypt-then-MAC AEAD. |
| `08-03` | [Public-Key Crypto, Diffie-Hellman & Merkle Proofs](curriculum/08-cryptography-security/03-public-key-merkle/README.md) | L2 | 75m | ✅ | Implement safe-prime Diffie-Hellman key exchange, deterministic Schnorr signatures (the algebra behind Ed25519), and domain-separated Merkle proofs. |
| `08-04` | TLS 1.3 Handshake, PKI & X.509 Certificate Chains | L3 | 90m | 🗓 | Implement a TLS 1.3 key-schedule & 1-RTT handshake state machine paired with X.509-style certificate chain and hostname verification. |
| `08-05` | [AuthN/AuthZ at Scale: OAuth2, JWT Pitfalls & Mini Zanzibar (ReBAC)](curriculum/08-cryptography-security/05-authn-authz-oauth2-zanzibar/README.md) | L2 | 75m | ✅ | Eliminate JWT algorithm-confusion bugs, implement OAuth2 PKCE token flows, and build a Google Zanzibar-style ReBAC authorization engine. |
| `08-06` | Web & Systems Exploitation/Defense (SQLi, SSRF, XSS, Timing Attacks) | L3 | 90m | 🗓 | Reproduce and remediate classic web and systems vulnerabilities—SQL injection, SSRF metadata bypasses, context-aware XSS, and path traversal. |
| `08-07` | Threat Modeling (STRIDE), Sandboxing & Supply Chain Security | L3 | 75m | 🗓 | Build capability-based execution sandboxes, signed SBOM/SLSA provenance verifiers, and automated STRIDE policy checkers. |
| `08-08` | Privacy Engineering: PII Redaction & Differential Privacy (ε-DP) | L3 | 75m | 🗓 | Protect sensitive datasets via deterministic PII tokenization, k-anonymity checks, and ε-differentially private Laplace/Gaussian mechanisms. |

**You will build:** A password/token service, an AEAD + padding-oracle lab, and a miniature Zanzibar authorization engine.

<a id="ch09"></a>

<div style="break-before: page;"></div>

## Module 09 — AI & ML Systems from First Principles

**Python · 7 lessons (6 published, 1 planned) · ~9h45m total**

Frameworks hide three ideas this chapter exposes: how gradients flow (autograd), how text becomes numbers (tokenization), and how transformers attend. You will implement each in pure Python, train a tiny language model end to end, then confront the systems problems — KV-cache inference, quantization, retrieval, evals, and prompt-injection — that decide whether an LLM works in production.

**You will learn to:**

- Derive the machinery: reverse-mode autodiff, byte-level BPE, multi-head causal attention and a GPT block.
- Train for real: cross-entropy, AdamW, clipping and schedules — then serve efficiently with KV cache, sampling, and INT8 quantization.
- Make agents safe and measurable: hybrid RAG, schema-validated tool calls, deterministic evals, and taint-tracked prompt-injection defences.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `09-01` | [Autograd Engine from Scratch](curriculum/09-ai-systems/01-autograd-from-scratch/README.md) | L2 | 75m | ✅ | Build a reverse-mode automatic differentiation engine (micrograd-style) and train an MLP from first principles. |
| `09-02` | [Byte-Pair Encoding (BPE) Tokenizer from Scratch](curriculum/09-ai-systems/02-bpe-tokenizer/README.md) | L2 | 75m | ✅ | Build a GPT-style byte-level BPE tokenizer (train, encode, decode) with deterministic merge ranking and lossless UTF-8 round-tripping. |
| `09-03` | [Multi-Head Causal Self-Attention & Transformer Block](curriculum/09-ai-systems/03-transformer-block/README.md) | L3 | 90m | ✅ | Build scaled dot-product attention, multi-head causal self-attention, LayerNorm, GELU FFN, and a GPT-style Pre-LN Transformer block in pure Python. |
| `09-04` | [Training Loops, AdamW & Tiny Language Model](curriculum/09-ai-systems/04-training-loops-adamw-tiny-lm/README.md) | L3 | 90m | ✅ | Assemble an end-to-end GPT training loop with cross-entropy loss, gradient clipping, cosine warmup schedules, and decoupled AdamW. |
| `09-05` | LLM Inference: KV Cache, Sampling & INT8 Quantization | L4 | 105m | 🗓 | Accelerate autoregressive decoding from O(T^2) to O(T) per step with a KV cache, top-k/top-p sampling, and symmetric INT8 weight quantization. |
| `09-06` | [Deterministic Evals, RAG & Sandboxed Tool-Calling Agents](curriculum/09-ai-systems/06-deterministic-evals-rag-agents/README.md) | L3 | 75m | ✅ | Build a hybrid BM25+vector RAG retriever, a schema-validated tool-calling loop, and a reproducible precision/recall/faithfulness eval harness. |
| `09-07` | [AI Safety: Prompt-Injection Defenses & Sandboxed Tool Permissions](curriculum/09-ai-systems/07-ai-safety-prompt-injection-sandboxing/README.md) | L3 | 75m | ✅ | Protect tool-using agents against indirect prompt injection using taint tracking, privilege separation, and human-approval policy gates. |

**You will build:** A micro-autograd engine, a BPE tokenizer, a Transformer block, a trained tiny LM, and a sandboxed RAG/agent harness.

<a id="ch10"></a>

<div style="break-before: page;"></div>

## Module 10 — Compilers, Interpreters & Developer Tooling

**Rust · 5 lessons (1 published, 4 planned) · ~8h00m total**

Compilers are the original build-a-system-from-first-principles project: text in, meaning out, with errors a human can act on. Starting with a span-tracking lexer and recursive-descent/Pratt parser, the chapter proceeds through bytecode VMs, type inference, SSA optimization, and the developer tooling (formatters, linters, language servers) that makes code livable. Only the first lesson is published so far; the rest is the planned arc.

**You will learn to:**

- Front end: lexing, parsing to a typed AST, precedence climbing, and error recovery that doesn't cascade.
- Middle/back end: bytecode compilation and a stack VM with closures, scope/type inference, and SSA optimization passes.
- Tooling: a pretty-printer formatter, lint rules with autofixes, and an incremental LSP server.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `10-01` | [Lexing, Recursive-Descent Parsing & ASTs](curriculum/10-compilers/01-lexing-pratt-parsing-ast/README.md) | L2 | 75m | ✅ | Build a span-tracking lexer and Pratt/recursive-descent parser that constructs typed ASTs with clean syntax-error recovery. |
| `10-02` | Bytecode Compiler & Stack-Based Virtual Machine | L3 | 105m | 🗓 | Compile ASTs into compact chunked bytecode and execute them on a stack-based VM with call frames, closures, and upvalues. |
| `10-03` | Static Type Checking, Scope Resolution & Type Inference | L3 | 90m | 🗓 | Implement lexical scope resolution, bidirectional type checking, and Hindley-Milner unification with occurs-check diagnostics. |
| `10-04` | Intermediate Representation (SSA) & Core Optimization Passes | L3 | 105m | 🗓 | Lower ASTs to a control-flow graph in Static Single Assignment (SSA) form and run constant folding, copy propagation, and dead-code elimination. |
| `10-05` | Developer Tooling: Formatter, Linter & Incremental LSP Server | L4 | 105m | 🗓 | Build a Wadler-style prettiest-printer formatter, AST lint rules with autofixes, and a JSON-RPC Language Server supporting diagnostics and go-to-definition. |

**You will build:** A working parser for a small language — the foundation the planned VM, type checker, and LSP lessons extend.

<a id="ch11"></a>

<div style="break-before: page;"></div>

## Module 11 — Data Engineering, Columnar Storage & Streaming

**Go · 5 lessons (0 published, 5 planned) · ~8h00m total**

Operational databases answer 'what is true now?'; data systems answer 'what happened, in order, at scale?' This planned chapter builds the columnar formats analytics actually runs on (Parquet-style encoding and predicate pushdown), the partitioned log behind Kafka, and the stream processor that must be correct about event time, watermarks, and exactly-once state.

**You will learn to:**

- Store columns, not rows: dictionary/RLE encoding, null bitmaps, zone maps, and vectorized execution over record batches.
- Log events durably: segmented partitioned broker, consumer groups, offset commits, and rebalancing.
- Process streams correctly: event-time windows and watermarks, Chandy-Lamport checkpointing for exactly-once state, and CDC.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `11-01` | Columnar File Format (Mini Parquet: RLE, Dictionary Encoding & Pushdown) | L3 | 90m | 🗓 | Design a row-group columnar file format with dictionary encoding, RLE, null bitmaps, and min/max zone-map predicate pushdown. |
| `11-02` | Partitioned Event Log & Consumer Groups (Mini Kafka) | L3 | 90m | 🗓 | Build a segmented append-only partitioned log broker with offset indexes, consumer groups, partition rebalancing, and committed offsets. |
| `11-03` | Stream Processing: Event-Time Windowing & Watermarks | L4 | 105m | 🗓 | Process out-of-order event streams accurately using tumbling/sliding/session windows, heuristic watermarks, and allowed-lateness triggers. |
| `11-04` | Vectorized Analytical Execution & Columnar Aggregations | L3 | 90m | 🗓 | Replace tuple-at-a-time Volcano calls with cache-friendly columnar record batches, selection vectors, and vectorized hash aggregations. |
| `11-05` | Exactly-Once Checkpointing, State Backends & Change Data Capture (CDC) | L4 | 105m | 🗓 | Implement Chandy-Lamport barrier checkpointing for exactly-once stateful stream operators alongside an ordered CDC WAL tailer. |

**You will build:** A mini-Parquet format, a mini-Kafka broker, and a streaming engine with checkpointed state — all planned, none published yet.

<a id="ch12"></a>

<div style="break-before: page;"></div>

## Module 12 — Hardware Sympathy, Lock-Free Concurrency & GPUs

**Rust · 5 lessons (0 published, 5 planned) · ~8h00m total**

An algorithm that ignores the memory hierarchy is a slowdown waiting to be measured. This planned, Rust-based chapter is hardware sympathy as a discipline: lock-free queues whose performance depends on cache-line padding, zero-copy I/O through mmap, SIMD-friendly data layouts, and the GPU roofline model that tells you whether a kernel is memory- or compute-bound before you write it.

**You will learn to:**

- Go lock-free: SPSC/MPMC ring buffers, memory orderings, per-slot sequence numbers, and false-sharing benchmarks.
- Stop copying bytes: mmap and vectored I/O with lifetime-borrowed, streaming binary parsers.
- Layout is performance: AoS vs. SoA, portable SIMD, and GPU warp/roofline analysis for tiled kernels.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `12-01` | Lock-Free SPSC Ring Buffer & False-Sharing Benchmarks | L3 | 90m | 🗓 | Implement a cache-line-padded lock-free SPSC ring buffer with Acquire/Release atomics and measure false-sharing vs. padded throughput. |
| `12-02` | Zero-Copy I/O, `mmap` & Streaming Binary Parsers | L3 | 90m | 🗓 | Bypass user-space buffer copies using memory-mapped I/O abstractions, vectored I/O, and lifetime-borrowed zero-copy parsers. |
| `12-03` | GPU Architecture, Roofline Model & Memory-Bound vs. Compute-Bound Kernels | L4 | 105m | 🗓 | Model GPU warps, SIMT divergence, shared-memory tiling, and roofline arithmetic intensity—then build an analytical kernel simulator and tiled CPU/SIMT matmul. |
| `12-04` | Data-Oriented Design (AoS vs. SoA) & SIMD Vectorization | L3 | 90m | 🗓 | Restructure Array-of-Structs into Struct-of-Arrays layouts and write portable SIMD/auto-vectorizable kernels for scanning and dot products. |
| `12-05` | Memory Ordering, Atomic State Machines & Lock-Free MPMC Queues | L4 | 105m | 🗓 | Reason formally about Relaxed/Acquire/Release/SeqCst memory orderings and build a bounded lock-free Vyukov MPMC queue with per-slot sequence numbers. |

**You will build:** Benchmarked lock-free queues and a GPU kernel simulator — a planned track that pairs naturally with Track 03's cache lessons.

<a id="ch13"></a>

<div style="break-before: page;"></div>

## Module 13 — Deterministic Simulation, Verification & Reliability

**Go · 5 lessons (5 published, 0 planned) · ~7h30m total**

Testing a distributed system by running it is like testing a bridge by driving over it until it falls. This chapter builds the instruments instead: deterministic simulation with seeded faults and virtual time, tail-latency mitigations, model checking over every interleaving, and linearizability checking against concurrent histories — the techniques behind Jepsen and FoundationDB-style testing.

**You will learn to:**

- Reproduce bugs deterministically: seeded discrete-event simulation with packet loss, partitions, and crash-restart injection.
- Defend the tail and the schema: hedged requests, load shedding, and zero-downtime expand-and-contract migrations.
- Prove (not hope): explicit-state model checking with counterexample traces, and linearizability/Jepsen-style history verification.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `13-01` | [Deterministic Simulation Testing (Seeded Fault-Injecting Network & Clock)](curriculum/13-simulation-verification/01-deterministic-simulation-testing/README.md) | L4 | 105m | ✅ | Build a single-process deterministic discrete-event simulator with virtual clocks, seeded PRNGs, packet drops/partitions, and crash-restart injection. |
| `13-02` | [The Tail at Scale: Hedged Requests & Load Shedding](curriculum/13-simulation-verification/02-tail-at-scale/README.md) | L3 | 75m | ✅ | Tame fan-out tail latency with bounded-budget hedged requests, concurrency load shedding, and partial fan-out results. |
| `13-03` | [Zero-Downtime Schema Migrations (Expand-and-Contract & Dual-Write Verification)](curriculum/13-simulation-verification/03-zero-downtime-schema-migrations/README.md) | L3 | 75m | ✅ | Execute backward-compatible expand-and-contract database migrations with throttled backfills, dual writes, and shadow-read verification. |
| `13-04` | [Model Checking, State-Space Exploration & Invariant Checking (Mini TLA+)](curriculum/13-simulation-verification/04-model-checking-mini-tlaplus/README.md) | L3 | 90m | ✅ | Build a tiny explicit-state model checker in Go that explores all interleavings of protocol state machines and outputs minimal counterexample traces. |
| `13-05` | [Linearizability Checking & Jepsen-Style Fault Harnesses](curriculum/13-simulation-verification/05-linearizability-jepsen-harnesses/README.md) | L4 | 105m | ✅ | Verify strict serializability/linearizability of concurrent operation histories using Wing & Gong / Porcupine-style interval graph search. |

**You will build:** A fault-injecting simulator, a mini-TLA+ model checker, and a linearizability checker for concurrent histories.

<a id="ch14"></a>

<div style="break-before: page;"></div>

## Module 14 — Numerical Computing, Probability & Quantitative Engineering

**Python · 5 lessons (5 published, 0 planned) · ~6h15m total**

Floating-point numbers lie politely: they overflow quietly, cancel catastrophically, and make A/B tests 'significant' by accident. This chapter gives you the survival skills — stable softmax/log-sum-exp, compensated summation, Little's Law for capacity — and the rigorous tools: queuing simulation, power analysis, Monte Carlo with variance reduction, and linear algebra implemented from scratch.

**You will learn to:**

- Compute stably: IEEE-754 literacy, Kahan summation, Welford variance, log-sum-exp and softmax without overflow.
- Model queues and experiments: M/M/1 and M/M/k simulation, Little's Law, Welch's t-test, CUPED, and peeking-proof sequential tests.
- Estimate risk: Monte Carlo with antithetic/control-variate/importance sampling, LU/Cholesky/SVD and gradient optimizers from scratch.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `14-01` | [Floating-Point Survival Guide: Log-Sum-Exp & Softmax Stability](curriculum/14-numerical-quant/01-floating-point-stability/README.md) | L2 | 60m | ✅ | Master IEEE-754 binary64 layout, Kahan compensated summation, Welford's online variance, and numerically stable Log-Sum-Exp / Softmax. |
| `14-02` | [Queuing Theory & Little's Law Simulator (M/M/1 & M/M/k)](curriculum/14-numerical-quant/02-queuing-theory-littles-law/README.md) | L2 | 75m | ✅ | Verify Little's Law (L = λW), Erlang-C pooling gains, and knee-of-the-curve saturation via discrete-event M/M/1 and M/M/k simulations. |
| `14-03` | [Experimentation & A/B Testing Evaluator (Power, Peeking & p-Values)](curriculum/14-numerical-quant/03-ab-testing-experimentation/README.md) | L2 | 75m | ✅ | Design statistically sound A/B tests: sample-size power analysis, Welch's t-test, CUPED variance reduction, and sequential testing without peeking bias. |
| `14-04` | [Monte Carlo Simulation, Variance Reduction & Tail-Risk Estimation](curriculum/14-numerical-quant/04-monte-carlo-variance-reduction/README.md) | L3 | 75m | ✅ | Accelerate Monte Carlo convergence using antithetic variates, control variates, and importance sampling for rare tail events and risk metrics. |
| `14-05` | [Numerical Linear Algebra & Optimization (LU/Cholesky, SVD & Gradient Methods)](curriculum/14-numerical-quant/05-numerical-linalg-optimization/README.md) | L3 | 90m | ✅ | Implement partial-pivoted LU, Cholesky decomposition, power/Jacobi SVD, and L-BFGS/conjugate gradient solvers from scratch in pure Python. |

**You will build:** A queuing simulator, an A/B-testing evaluator, and a numerical linear-algebra toolkit.

<a id="ch15"></a>

<div style="break-before: page;"></div>

## Module 15 — Browser Internals, Reactive UI & Local-First CRDTs

**Python · 5 lessons (4 published, 1 planned) · ~6h45m total**

The browser and the collaborative editor look unrelated until you notice both answer the same question: how does local, asynchronous change become one consistent view? This chapter builds CRDTs that converge without coordination, the signal graphs that power modern reactive UI, and the parsing/layout pipeline that turns HTML and CSS into pixels within a 16.6 ms frame budget.

**You will learn to:**

- Converge without a server: G/PN-counters, LWW-element-sets, OR-sets — commutativity, associativity, idempotency in code.
- React efficiently: glitch-free signals with automatic dependency tracking, batching, and topological propagation.
- Render from scratch: HTML/CSS parsing, DOM + selector matching with cascade, box layout, paint lists, and frame profiling — plus (planned) offline-first RGA sync.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `15-01` | [CRDTs from Scratch (G-Counter, LWW-Element-Set & Collaborative State)](curriculum/15-frontend-crdts/01-crdts-from-scratch/README.md) | L3 | 75m | ✅ | Build convergent state-based CRDTs (G-Counter, PN-Counter, LWW-Element-Set, OR-Set) satisfying commutativity, associativity, and idempotency. |
| `15-02` | [Fine-Grained Reactive Graph (Signals & Dependency Tracking)](curriculum/15-frontend-crdts/02-fine-grained-reactive-graph/README.md) | L2 | 75m | ✅ | Build a glitch-free Signal/Computed/Effect reactive runtime with automatic dependency tracking, batching, and topological propagation. |
| `15-03` | [Browser Rendering Pipeline: Layout, Paint & Frame-Budget Profiling](curriculum/15-frontend-crdts/03-browser-rendering-pipeline/README.md) | L2 | 75m | ✅ | Implement a simplified CSS box-model layout engine, dirty-subtree invalidation, paint display-list builder, and 16.6ms frame-budget profiler. |
| `15-04` | [HTML/CSS Parser, DOM Tree & Selector Matching Engine](curriculum/15-frontend-crdts/04-html-css-dom-selector-engine/README.md) | L2 | 75m | ✅ | Parse HTML and CSS stylesheets from scratch, build a DOM node tree, and resolve CSS specificity and cascade rules right-to-left. |
| `15-05` | Local-First Sync Engine: Offline Mutation Queue, Causal Sync & Sequence CRDTs (RGA) | L4 | 105m | 🗓 | Build a collaborative text/list CRDT (RGA/Logoot) paired with an offline mutation queue, Lamport-ordered causal sync, and compaction. |

**You will build:** Convergent CRDTs, a reactive runtime, a mini browser pipeline, and a selector-matching engine.

<a id="ch16"></a>

<div style="break-before: page;"></div>

## Module 16 — Large-Scale System Design, APIs & Capstones

**Go · 5 lessons (4 published, 1 planned) · ~9h30m total**

Individual lessons teach parts; capstones force integration under trade-offs. Here the storage engine gains sharding and Raft, the search index gains scatter-gather fan-out, and the load balancer becomes a multi-tenant API gateway — each with the operational concerns (leases, fencing, quotas, schema evolution) that interviews and production both demand. This is where earlier chapters stop being exercises.

**You will learn to:**

- Evolve wire formats safely: TLV/Protobuf-style encoding with forward/backward compatibility checking.
- Integrate at scale: a linearizable distributed KV store (WAL+LSM+hashing+Raft) and a sharded search engine with top-k merge.
- Operate the platform: a DAG job scheduler with leases/fencing/dead-letter queues, and a rate-limited multi-tenant API gateway.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `16-01` | Wire-Protocol & Schema Evolution (Backward/Forward Compatibility) | L3 | 75m | 🗓 | Build a Protobuf-style TLV binary wire encoder/decoder and schema-compatibility checker enforcing safe forward/backward evolution. |
| `16-02` | [Capstone: Distributed Key-Value Store (WAL + LSM + Consistent Hashing + Raft)](curriculum/16-system-design-capstones/02-capstone-distributed-kv-store/README.md) | L4 | 150m | ✅ | Integrate sharding, Raft replication groups, and persistent WAL/LSM storage into a fault-tolerant linearizable distributed KV cluster. |
| `16-03` | [Capstone: Mini Distributed Search Engine (Inverted Index + TF-IDF + Sharding)](curriculum/16-system-design-capstones/03-capstone-distributed-search-engine/README.md) | L4 | 120m | ✅ | Build a scatter-gather distributed full-text search engine with partitioned inverted indexes, global IDF statistics, hedged fan-out, and top-k merge. |
| `16-04` | [Distributed Job Scheduler & Workflow Orchestrator (Leases, DAGs & Dead-Letter Queues)](curriculum/16-system-design-capstones/04-distributed-job-scheduler-dag/README.md) | L3 | 105m | ✅ | Build a fault-tolerant workflow orchestrator supporting DAG dependencies, worker leases with fencing tokens, retries, and dead-letter queues. |
| `16-05` | [Capstone: Multi-Tenant Rate-Limited API Gateway & Edge Control Plane](curriculum/16-system-design-capstones/05-capstone-api-gateway-control-plane/README.md) | L4 | 120m | ✅ | Combine dynamic route hot-reload, JWT/HMAC auth, per-tenant quota enforcement, circuit breaking, and observability in a multi-tenant gateway. |

**You will build:** Four production-shaped systems — distributed KV, distributed search, a workflow orchestrator, and an API gateway.

<a id="ch17"></a>

<div style="break-before: page;"></div>

## Module 17 — Compression & Information Theory

**Python · 5 lessons (5 published, 0 planned) · ~6h45m total**

Compression is applied probability: predict well, then encode the surprises cheaply. From Shannon entropy and Huffman codes this chapter reaches the ideas inside gzip, LZ4, bzip2, Parquet, and Prometheus — sliding-window matching, arithmetic/rANS coding below one bit per symbol, Burrows-Wheeler clustering, and delta/Gorilla float codecs for time series.

**You will learn to:**

- Start from theory: entropy, Kraft's inequality, and canonical Huffman codes; then LZ77 matching and a mini-LZ4 format.
- Beat the bit floor: arithmetic coding and rANS, plus BWT + move-to-front + Huffman (mini-bzip2).
- Compress structure, not bytes: varint/zigzag, frame-of-reference bit-packing, delta-of-delta, and Gorilla XOR float encoding.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `17-01` | [Entropy, Information Theory & Huffman Prefix Coding](curriculum/17-compression-info-theory/01-entropy-huffman-prefix-coding/README.md) | L2 | 60m | ✅ | Connect Shannon entropy and Kraft's inequality to optimal prefix-free codes by building a canonical Huffman bit-level compressor. |
| `17-02` | [LZ77 Sliding Window & Mini-LZ4 Compression](curriculum/17-compression-info-theory/02-lz77-sliding-window-mini-lz4/README.md) | L3 | 90m | ✅ | Exploit repeated substrings using hash-chain LZ77 match finding and encode fast token streams in an LZ4-inspired block format. |
| `17-03` | [Arithmetic Coding & Asymmetric Numeral Systems (rANS)](curriculum/17-compression-info-theory/03-arithmetic-coding-rans/README.md) | L3 | 90m | ✅ | Break Huffman's 1-bit-per-symbol floor using integer range arithmetic coding and modern single-state rANS entropy coders. |
| `17-04` | [Burrows-Wheeler Transform (BWT), Move-to-Front & Block Sorting (Mini bzip2)](curriculum/17-compression-info-theory/04-bwt-mtf-block-sorting/README.md) | L3 | 90m | ✅ | Cluster identical contexts reversibly via the Burrows-Wheeler Transform, Move-to-Front coding, and zero-run-length + Huffman compression. |
| `17-05` | [Specialized Columnar & Delta Codecs (Varint, ZigZag, Gorilla Float & Frame-of-Reference)](curriculum/17-compression-info-theory/05-columnar-delta-gorilla-codecs/README.md) | L3 | 75m | ✅ | Implement integer and time-series codecs used in ClickHouse, Parquet, and Prometheus—Delta-of-Delta, Frame-of-Reference bit-packing, and Gorilla XOR floats. |

**You will build:** Five codecs spanning general-purpose, stream, and columnar/time-series compression.

<a id="ch18"></a>

<div style="break-before: page;"></div>

## Module 18 — Production Observability, APM & Ops Tooling

**Python · 7 lessons (1 published, 6 planned) · ~7h45m total**

You cannot fix what you cannot see, and 'add some logs' is not instrumentation. This chapter separates the four signals — metrics, traces, logs, profiles — and the tools built on them (Prometheus, Grafana, OpenTelemetry, Loki, Sentry, Pyroscope): RED/USE dashboards, SLO burn-rate alerts that page on user impact, and flamegraphs that name the exact regressed function.

**You will learn to:**

- Measure correctly: counters/histograms without cardinality explosions, PromQL-style queries, and RED/USE + SLO burn-rate alerting.
- Follow one request everywhere: W3C trace-context propagation, span trees, tail sampling, and trace-correlated structured logs with PII redaction.
- Ship safely: error fingerprinting and release health, continuous/differential profiling, and feature flags with kill switches.

| ID | Lesson | Level | Time | Status | What it covers |
|---|---|---|---|---|---|
| `18-01` | Metrics, Histograms & PromQL / NRQL Queries (Prometheus & New Relic) | L1 | 60m | 🗓 | Build a time-series metrics registry (Counter, Gauge, Histogram) with a PromQL/NRQL-style query evaluator and guard against high-cardinality label explosions. |
| `18-02` | Grafana Dashboards (RED/USE) & Multi-Window SLO Burn-Rate Alerting | L2 | 75m | 🗓 | Design RED/USE observability dashboards and implement Google SRE multi-window SLO error-budget burn-rate alerting with grouping and flapping suppression. |
| `18-03` | Distributed Tracing & APM (OpenTelemetry, Jaeger, Tempo & New Relic) | L2 | 75m | 🗓 | Implement W3C traceparent context propagation, parent-child span trees, critical-path latency attribution, and tail-based error/slow-trace sampling. |
| `18-04` | Structured Logging & Log Pipelines (Grafana Loki, ELK & New Relic Logs) | L2 | 60m | 🗓 | Build a structured JSON log ingestion pipeline with trace_id correlation, automated PII/secret redaction, and Loki-style label-indexed querying. |
| `18-05` | Error Tracking, Stack Fingerprinting & Release Health (Sentry & Datadog) | L2 | 60m | 🗓 | Implement Sentry-style stack-trace normalization and issue fingerprinting, spike/regression detection, and crash-free session release health scoring. |
| `18-06` | [Continuous Profiling & Differential Flamegraphs (Pyroscope & Parca)](curriculum/18-production-observability/06-continuous-profiling-flamegraph-diffs/README.md) | L3 | 75m | ✅ | Parse folded stack samples into flamegraph prefix trees, compute differential flamegraphs between releases, and isolate CPU and allocation regressions. |
| `18-07` | Feature Flags, Progressive Rollouts & Kill Switches (LaunchDarkly & Statsig) | L2 | 60m | 🗓 | Build a deterministic feature-flag evaluation engine with consistent hashing percentage rollouts, attribute targeting rules, and instant kill switches. |

**You will build:** An APM/observability stack in miniature — metrics registry, tracing, log pipeline, error tracker, profiler, and flag engine (mostly planned; profiling is published).

---

*Single source of truth: `curriculum/lesson_plan.json`. Start with `./learn doctor`, then `./learn start 00-01`. Good luck — build it, don't just read it.*

