# Sequential Learning Path

Follow these lessons in order for a curated, end-to-end journey from core foundations to distributed systems and AI from scratch.

> Tip: Run `./learn next` at any time to see the next unlocked lesson based on your progress.

| # | ID | Lesson | Track | Level | Language | Est. Time | Prerequisites |
|---|---|---|---|---|---|---|---|
| 1 | `00-01` | [Clean Code, Modularity & API Design](curriculum/00-foundations/01-clean-code-api-design/README.md) | `00-foundations` | **L1** | `python` | 60m | — |
| 2 | `01-01` | [Complexity, Amortization & Memory Layout](curriculum/01-algorithms/01-complexity-amortization-memory-layout/README.md) | `01-algorithms` | **L1** | `python` | 60m | — |
| 3 | `01-02` | [Hash Tables & Robin Hood Hashing](curriculum/01-algorithms/02-robin-hood-hashing/README.md) | `01-algorithms` | **L1** | `python` | 60m | — |
| 4 | `00-02` | [Testing Mastery: Unit, Property-Based & Fuzzing](curriculum/00-foundations/02-testing-mastery-property-fuzz/README.md) | `00-foundations` | **L1** | `python` | 60m | `00-01` |
| 5 | `01-03` | [Trees, Heaps & Priority Queues](curriculum/01-algorithms/03-trees-heaps-priority-queues/README.md) | `01-algorithms` | **L1** | `python` | 60m | `01-01` |
| 6 | `02-01` | [Git Internals from Scratch](curriculum/02-version-control/01-git-internals/README.md) | `02-version-control` | **L1** | `python` | 60m | — |
| 7 | `02-02` | [Branching, Rebasing, Bisect & History Recovery](curriculum/02-version-control/02-branching-rebasing-bisect/README.md) | `02-version-control` | **L1** | `python` | 60m | `02-01` |
| 8 | `08-01` | [Hashing, HMAC, Constant-Time & Password KDFs](curriculum/08-cryptography-security/01-hashing-hmac-kdf/README.md) | `08-cryptography-security` | **L1** | `python` | 60m | — |
| 9 | `00-03` | [Debugging, Logging & Root-Cause Analysis](curriculum/00-foundations/03-debugging-logging-rca/README.md) | `00-foundations` | **L1** | `python` | 60m | `00-02` |
| 10 | `00-04` | [Concurrency: Bounded Queue & Worker Pool](curriculum/00-foundations/04-concurrency-primitives/README.md) | `00-foundations` | **L2** | `python` | 60m | `01-02` |
| 11 | `00-05` | [Back-of-the-Envelope Estimation — Jeff Dean's Numbers](curriculum/00-foundations/05-back-of-the-envelope-estimation/README.md) | `00-foundations` | **L2** | `python` | 60m | `00-04` |
| 12 | `01-04` | [Graphs, Shortest Paths & Dependency Resolution](curriculum/01-algorithms/04-graphs-shortest-paths-dag/README.md) | `01-algorithms` | **L2** | `python` | 75m | `01-02`, `01-03` |
| 13 | `01-05` | [Dynamic Programming & Myers Diff Algorithm](curriculum/01-algorithms/05-dp-myers-diff/README.md) | `01-algorithms` | **L2** | `python` | 75m | `01-01` |
| 14 | `01-06` | [Tries, Inverted Indexes & Full-Text Search](curriculum/01-algorithms/06-tries-inverted-indexes/README.md) | `01-algorithms` | **L2** | `python` | 75m | `01-02` |
| 15 | `03-01` | [Bits, Memory, Pointers & Binary Serialization](curriculum/03-systems-os/01-bits-memory-binary-serialization/README.md) | `03-systems-os` | **L1** | `rust` | 60m | — |
| 16 | `04-01` | [Sockets, TCP/UDP & Length-Prefixed Framing](curriculum/04-networking/01-sockets-tcp-udp-framing/README.md) | `04-networking` | **L1** | `go` | 60m | — |
| 17 | `04-02` | [HTTP/1.1 Server from Raw Sockets](curriculum/04-networking/02-http-from-sockets/README.md) | `04-networking` | **L2** | `go` | 90m | `00-04` |
| 18 | `05-01` | [Crash-Safe Write-Ahead Log (WAL)](curriculum/05-storage-systems/01-write-ahead-log/README.md) | `05-storage-systems` | **L2** | `go` | 75m | `01-02` |
| 19 | `00-06` | [Reading & Refactoring Legacy Codebases — Characterization Tests & Seams](curriculum/00-foundations/06-refactoring-legacy-codebases/README.md) | `00-foundations` | **L2** | `python` | 75m | `00-02`, `00-03` |
| 20 | `02-03` | [Code Review, CI Pipelines & Release Engineering](curriculum/02-version-control/03-code-review-ci-release/README.md) | `02-version-control` | **L2** | `python` | 60m | `02-02`, `00-02` |
| 21 | `02-04` | [Content-Addressed Incremental Build Runner — Mini Bazel / Make](curriculum/02-version-control/04-incremental-build-runner/README.md) | `02-version-control` | **L2** | `python` | 75m | `02-01`, `01-04` |
| 22 | `03-02` | [Processes, Virtual Memory & Unix Shell from Scratch](curriculum/03-systems-os/02-unix-shell-from-scratch/README.md) | `03-systems-os` | **L2** | `rust` | 90m | `03-01` |
| 23 | `04-03` | [DNS Packet Parser & Resolver Client](curriculum/04-networking/03-dns-packet-parser-resolver/README.md) | `04-networking` | **L2** | `go` | 75m | `04-01` |
| 24 | `05-02` | [Bitcask Key-Value Store with Compaction](curriculum/05-storage-systems/02-bitcask-kv/README.md) | `05-storage-systems` | **L2** | `go` | 90m | `05-01` |
| 25 | `06-01` | [Failure Modes, Retries, Circuit Breakers & Idempotency](curriculum/06-distributed-systems/01-resilient-rpcs-idempotency/README.md) | `06-distributed-systems` | **L2** | `go` | 75m | `04-01` |
| 26 | `06-03` | [Partitioning & Consistent Hashing](curriculum/06-distributed-systems/03-consistent-hashing/README.md) | `06-distributed-systems` | **L3** | `go` | 75m | `01-02` |
| 27 | `07-01` | [Containers from Scratch & Multi-Stage Dockerfiles](curriculum/07-cloud-sre/01-containers-from-scratch/README.md) | `07-cloud-sre` | **L2** | `go` | 75m | `04-02` |
| 28 | `10-01` | [Lexing, Recursive-Descent Parsing & ASTs](curriculum/10-compilers/01-lexing-pratt-parsing-ast/README.md) | `10-compilers` | **L2** | `rust` | 75m | `03-01` |
| 29 | `15-02` | [Fine-Grained Reactive Graph (Signals & Dependency Tracking)](curriculum/15-frontend-crdts/02-fine-grained-reactive-graph/README.md) | `15-frontend-crdts` | **L2** | `python` | 75m | `01-04` |
| 30 | `15-04` | [HTML/CSS Parser, DOM Tree & Selector Matching Engine](curriculum/15-frontend-crdts/04-html-css-dom-selector-engine/README.md) | `15-frontend-crdts` | **L2** | `python` | 75m | `01-03` |
| 31 | `17-01` | [Entropy, Information Theory & Huffman Prefix Coding](curriculum/17-compression-info-theory/01-entropy-huffman-prefix-coding/README.md) | `17-compression-info-theory` | **L2** | `python` | 60m | `01-03` |
| 32 | `03-06` | [Linux & Production Forensics — FD Leaks, Thread Dumps & Flamegraphs](curriculum/03-systems-os/06-linux-production-forensics/README.md) | `03-systems-os` | **L2** | `rust` | 75m | `03-02` |
| 33 | `07-02` | [Kubernetes Control Loops & Production Manifests](curriculum/07-cloud-sre/02-kubernetes-control-loops/README.md) | `07-cloud-sre` | **L2** | `go` | 90m | `07-01` |
| 34 | `09-01` | [Autograd Engine from Scratch](curriculum/09-ai-systems/01-autograd-from-scratch/README.md) | `09-ai-systems` | **L2** | `python` | 75m | `01-02` |
| 35 | `15-03` | [Browser Rendering Pipeline: Layout, Paint & Frame-Budget Profiling](curriculum/15-frontend-crdts/03-browser-rendering-pipeline/README.md) | `15-frontend-crdts` | **L2** | `python` | 75m | `15-02` |
| 36 | `09-02` | [Byte-Pair Encoding (BPE) Tokenizer from Scratch](curriculum/09-ai-systems/02-bpe-tokenizer/README.md) | `09-ai-systems` | **L2** | `python` | 75m | `01-02` |
| 37 | `08-02` | [Symmetric Encryption, Padding Oracles & AEAD](curriculum/08-cryptography-security/02-symmetric-aead/README.md) | `08-cryptography-security` | **L2** | `python` | 90m | `08-01` |
| 38 | `08-03` | [Public-Key Crypto, Diffie-Hellman & Merkle Proofs](curriculum/08-cryptography-security/03-public-key-merkle/README.md) | `08-cryptography-security` | **L2** | `python` | 75m | `08-01` |
| 39 | `08-04` | [TLS 1.3 Handshake, PKI & X.509 Certificate Chains](curriculum/08-cryptography-security/04-tls13-pki-x509/README.md) | `08-cryptography-security` | **L3** | `python` | 90m | `08-02`, `08-03` |
| 40 | `08-05` | [AuthN/AuthZ at Scale: OAuth2, JWT Pitfalls & Mini Zanzibar (ReBAC)](curriculum/08-cryptography-security/05-authn-authz-oauth2-zanzibar/README.md) | `08-cryptography-security` | **L2** | `python` | 75m | `08-01`, `08-03` |
| 41 | `14-01` | [Floating-Point Survival Guide: Log-Sum-Exp & Softmax Stability](curriculum/14-numerical-quant/01-floating-point-stability/README.md) | `14-numerical-quant` | **L2** | `python` | 60m | `01-02` |
| 42 | `08-06` | [Web & Systems Exploitation/Defense (SQLi, SSRF, XSS, Timing Attacks)](curriculum/08-cryptography-security/06-web-systems-exploitation-defense/README.md) | `08-cryptography-security` | **L3** | `python` | 90m | `08-01` |
| 43 | `08-07` | [Threat Modeling (STRIDE), Sandboxing & Supply Chain Security](curriculum/08-cryptography-security/07-threat-modeling-sandboxing-supply-chain/README.md) | `08-cryptography-security` | **L3** | `python` | 75m | `08-03` |
| 44 | `08-08` | [Privacy Engineering: PII Redaction & Differential Privacy (ε-DP)](curriculum/08-cryptography-security/08-privacy-engineering-dp/README.md) | `08-cryptography-security` | **L3** | `python` | 75m | `08-01` |
| 45 | `09-03` | [Multi-Head Causal Self-Attention & Transformer Block](curriculum/09-ai-systems/03-transformer-block/README.md) | `09-ai-systems` | **L3** | `python` | 90m | `09-01`, `09-02`, `14-01` |
| 46 | `14-02` | [Queuing Theory & Little's Law Simulator (M/M/1 & M/M/k)](curriculum/14-numerical-quant/02-queuing-theory-littles-law/README.md) | `14-numerical-quant` | **L2** | `python` | 75m | `14-01` |
| 47 | `14-03` | [Experimentation & A/B Testing Evaluator (Power, Peeking & p-Values)](curriculum/14-numerical-quant/03-ab-testing-experimentation/README.md) | `14-numerical-quant` | **L2** | `python` | 75m | `14-01` |
| 48 | `06-02` | [Logical Clocks, Causality & Vector Clocks](curriculum/06-distributed-systems/02-logical-vector-clocks/README.md) | `06-distributed-systems` | **L3** | `go` | 75m | `01-02` |
| 49 | `13-02` | [The Tail at Scale: Hedged Requests & Load Shedding](curriculum/13-simulation-verification/02-tail-at-scale/README.md) | `13-simulation-verification` | **L3** | `go` | 75m | `06-03` |
| 50 | `06-05` | [Consensus: Raft Leader Election & Log Replication](curriculum/06-distributed-systems/05-raft-consensus/README.md) | `06-distributed-systems` | **L4** | `go` | 120m | `05-01`, `06-02`, `06-03` |
| 51 | `05-07` | [SQL Mastery, Composite Indexes & Query Plan Optimization](curriculum/05-storage-systems/07-sql-mastery-query-optimization/README.md) | `05-storage-systems` | **L2** | `go` | 75m | `05-04` |
| 52 | `09-04` | [Training Loops, AdamW & Tiny Language Model](curriculum/09-ai-systems/04-training-loops-adamw-tiny-lm/README.md) | `09-ai-systems` | **L3** | `python` | 90m | `09-03` |
| 53 | `14-04` | [Monte Carlo Simulation, Variance Reduction & Tail-Risk Estimation](curriculum/14-numerical-quant/04-monte-carlo-variance-reduction/README.md) | `14-numerical-quant` | **L3** | `python` | 75m | `14-01` |
| 54 | `14-05` | [Numerical Linear Algebra & Optimization (LU/Cholesky, SVD & Gradient Methods)](curriculum/14-numerical-quant/05-numerical-linalg-optimization/README.md) | `14-numerical-quant` | **L3** | `python` | 90m | `14-01` |
| 55 | `09-06` | [Deterministic Evals, RAG & Sandboxed Tool-Calling Agents](curriculum/09-ai-systems/06-deterministic-evals-rag-agents/README.md) | `09-ai-systems` | **L3** | `python` | 75m | `01-06`, `09-02` |
| 56 | `09-07` | [AI Safety: Prompt-Injection Defenses & Sandboxed Tool Permissions](curriculum/09-ai-systems/07-ai-safety-prompt-injection-sandboxing/README.md) | `09-ai-systems` | **L3** | `python` | 75m | `09-06`, `08-07` |
| 57 | `01-07` | [Probabilistic Data Structures: Bloom Filter, CMS & HLL](curriculum/01-algorithms/07-probabilistic-data-structures/README.md) | `01-algorithms` | **L3** | `python` | 90m | `01-02` |
| 58 | `05-03` | [LSM-Trees, Memtables & SSTables](curriculum/05-storage-systems/03-lsm-trees-memtables-sstables/README.md) | `05-storage-systems` | **L3** | `go` | 105m | `05-01`, `01-07` |
| 59 | `05-04` | [Disk-Backed B+Tree Index](curriculum/05-storage-systems/04-disk-backed-bplustree/README.md) | `05-storage-systems` | **L3** | `go` | 120m | `05-01` |
| 60 | `05-05` | [Volcano Query Execution Engine](curriculum/05-storage-systems/05-volcano-query-execution-engine/README.md) | `05-storage-systems` | **L3** | `go` | 90m | `05-04` |
| 61 | `05-06` | [Transactions, ACID & Snapshot Isolation (MVCC)](curriculum/05-storage-systems/06-transactions-acid-mvcc/README.md) | `05-storage-systems` | **L4** | `go` | 120m | `05-03`, `05-04` |
| 62 | `06-04` | [Replication: Leader-Follower & Dynamo Quorums](curriculum/06-distributed-systems/04-replication-quorums/README.md) | `06-distributed-systems` | **L3** | `go` | 90m | `06-02`, `06-03` |
| 63 | `06-06` | [Distributed Transactions (2PC) & Outbox Pattern](curriculum/06-distributed-systems/06-distributed-transactions-2pc-outbox/README.md) | `06-distributed-systems` | **L4** | `go` | 105m | `06-05`, `05-01` |
| 64 | `13-01` | [Deterministic Simulation Testing (Seeded Fault-Injecting Network & Clock)](curriculum/13-simulation-verification/01-deterministic-simulation-testing/README.md) | `13-simulation-verification` | **L4** | `go` | 105m | `06-02`, `06-05` |
| 65 | `04-04` | [L7 Load Balancer & Token-Bucket Rate Limiter](curriculum/04-networking/04-l7-load-balancer-rate-limiter/README.md) | `04-networking` | **L3** | `go` | 90m | `04-02` |
| 66 | `13-05` | [Linearizability Checking & Jepsen-Style Fault Harnesses](curriculum/13-simulation-verification/05-linearizability-jepsen-harnesses/README.md) | `13-simulation-verification` | **L4** | `go` | 105m | `13-01`, `06-05` |
| 67 | `04-05` | [HTTP/2 Framing, Multiplexing & Flow Control](curriculum/04-networking/05-http2-framing-multiplexing/README.md) | `04-networking` | **L3** | `go` | 90m | `04-02` |
| 68 | `04-06` | [Reliable Transport over UDP — Congestion Control & ARQ](curriculum/04-networking/06-reliable-transport-over-udp/README.md) | `04-networking` | **L3** | `go` | 90m | `04-01` |
| 69 | `07-03` | [Declarative IaC Diff/Apply & Canary Rollouts](curriculum/07-cloud-sre/03-declarative-iac-canary-rollouts/README.md) | `07-cloud-sre` | **L3** | `go` | 90m | `07-02`, `01-04` |
| 70 | `07-04` | [Observability: Metrics, Structured Logs & Tracing](curriculum/07-cloud-sre/04-observability-metrics-logs-tracing/README.md) | `07-cloud-sre` | **L3** | `go` | 75m | `04-02` |
| 71 | `13-03` | [Zero-Downtime Schema Migrations (Expand-and-Contract & Dual-Write Verification)](curriculum/13-simulation-verification/03-zero-downtime-schema-migrations/README.md) | `13-simulation-verification` | **L3** | `go` | 75m | `05-07` |
| 72 | `17-02` | [LZ77 Sliding Window & Mini-LZ4 Compression](curriculum/17-compression-info-theory/02-lz77-sliding-window-mini-lz4/README.md) | `17-compression-info-theory` | **L3** | `python` | 90m | `17-01`, `01-02` |
| 73 | `13-04` | [Model Checking, State-Space Exploration & Invariant Checking (Mini TLA+)](curriculum/13-simulation-verification/04-model-checking-mini-tlaplus/README.md) | `13-simulation-verification` | **L3** | `go` | 90m | `06-02`, `01-04` |
| 74 | `17-03` | [Arithmetic Coding & Asymmetric Numeral Systems (rANS)](curriculum/17-compression-info-theory/03-arithmetic-coding-rans/README.md) | `17-compression-info-theory` | **L3** | `python` | 90m | `17-01` |
| 75 | `16-04` | [Distributed Job Scheduler & Workflow Orchestrator (Leases, DAGs & Dead-Letter Queues)](curriculum/16-system-design-capstones/04-distributed-job-scheduler-dag/README.md) | `16-system-design-capstones` | **L3** | `go` | 105m | `01-04`, `06-01` |
| 76 | `17-04` | [Burrows-Wheeler Transform (BWT), Move-to-Front & Block Sorting (Mini bzip2)](curriculum/17-compression-info-theory/04-bwt-mtf-block-sorting/README.md) | `17-compression-info-theory` | **L3** | `python` | 90m | `17-01` |
| 77 | `15-01` | [CRDTs from Scratch (G-Counter, LWW-Element-Set & Collaborative State)](curriculum/15-frontend-crdts/01-crdts-from-scratch/README.md) | `15-frontend-crdts` | **L3** | `python` | 75m | `06-02` |
| 78 | `17-05` | [Specialized Columnar & Delta Codecs (Varint, ZigZag, Gorilla Float & Frame-of-Reference)](curriculum/17-compression-info-theory/05-columnar-delta-gorilla-codecs/README.md) | `17-compression-info-theory` | **L3** | `python` | 75m | `17-01`, `14-01` |
| 79 | `02-05` | [Packfiles, Delta Compression & Three-Way Merge Engine](curriculum/02-version-control/05-packfiles-delta-three-way-merge/README.md) | `02-version-control` | **L3** | `python` | 90m | `02-01`, `01-05` |
| 80 | `18-06` | [Continuous Profiling & Differential Flamegraphs (Pyroscope & Parca)](curriculum/18-production-observability/06-continuous-profiling-flamegraph-diffs/README.md) | `18-production-observability` | **L3** | `python` | 75m | `18-01`, `03-04` |
| 81 | `16-02` | [Capstone: Distributed Key-Value Store (WAL + LSM + Consistent Hashing + Raft)](curriculum/16-system-design-capstones/02-capstone-distributed-kv-store/README.md) | `16-system-design-capstones` | **L4** | `go` | 150m | `05-03`, `06-03`, `06-05` |
| 82 | `16-03` | [Capstone: Mini Distributed Search Engine (Inverted Index + TF-IDF + Sharding)](curriculum/16-system-design-capstones/03-capstone-distributed-search-engine/README.md) | `16-system-design-capstones` | **L4** | `go` | 120m | `01-06`, `06-03`, `13-02` |
| 83 | `16-05` | [Capstone: Multi-Tenant Rate-Limited API Gateway & Edge Control Plane](curriculum/16-system-design-capstones/05-capstone-api-gateway-control-plane/README.md) | `16-system-design-capstones` | **L4** | `go` | 120m | `04-04`, `07-04`, `06-01` |
| 84 | `11-05` | [Exactly-Once Checkpointing, State Backends & Change Data Capture (CDC)](curriculum/11-data-streaming/05-checkpointing-state-cdc/README.md) | `11-data-streaming` | **L4** | `go` | 105m | `11-03`, `05-02` |
| 85 | `11-01` | [Columnar File Format (Mini Parquet: RLE, Dictionary Encoding & Pushdown)](curriculum/11-data-streaming/01-columnar-file-format-mini-parquet/README.md) | `11-data-streaming` | **L3** | `go` | 90m | `05-01` |
| 86 | `11-02` | [Partitioned Event Log & Consumer Groups (Mini Kafka)](curriculum/11-data-streaming/02-partitioned-event-log-mini-kafka/README.md) | `11-data-streaming` | **L3** | `go` | 90m | `05-01`, `06-03` |
| 87 | `16-01` | [Wire-Protocol & Schema Evolution (Backward/Forward Compatibility)](curriculum/16-system-design-capstones/01-wire-protocol-schema-evolution/README.md) | `16-system-design-capstones` | **L3** | `go` | 75m | `04-01` |
| 88 | `11-04` | [Vectorized Analytical Execution & Columnar Aggregations](curriculum/11-data-streaming/04-vectorized-analytical-execution/README.md) | `11-data-streaming` | **L3** | `go` | 90m | `11-01`, `05-05` |
| 89 | `18-01` | [Metrics, Histograms & PromQL / NRQL Queries (Prometheus & New Relic)](curriculum/18-production-observability/01-metrics-promql-nrql/README.md) | `18-production-observability` | **L1** | `python` | 60m | `01-02` |
| 90 | `18-02` | [Grafana Dashboards (RED/USE) & Multi-Window SLO Burn-Rate Alerting](curriculum/18-production-observability/02-dashboards-slo-burn-rate-alerting/README.md) | `18-production-observability` | **L2** | `python` | 75m | `18-01` |
| 91 | `18-03` | [Distributed Tracing & APM (OpenTelemetry, Jaeger, Tempo & New Relic)](curriculum/18-production-observability/03-distributed-tracing-opentelemetry-apm/README.md) | `18-production-observability` | **L2** | `python` | 75m | `18-01`, `00-03` |
| 92 | `18-04` | [Structured Logging & Log Pipelines (Grafana Loki, ELK & New Relic Logs)](curriculum/18-production-observability/04-structured-logging-loki-pipelines/README.md) | `18-production-observability` | **L2** | `python` | 60m | `00-03`, `18-01` |
| 93 | `18-05` | [Error Tracking, Stack Fingerprinting & Release Health (Sentry & Datadog)](curriculum/18-production-observability/05-error-tracking-fingerprinting-releases/README.md) | `18-production-observability` | **L2** | `python` | 60m | `18-04` |
| 94 | `18-07` | [Feature Flags, Progressive Rollouts & Kill Switches (LaunchDarkly & Statsig)](curriculum/18-production-observability/07-feature-flags-dynamic-config-rollouts/README.md) | `18-production-observability` | **L2** | `python` | 60m | `01-02`, `18-02` |
| 95 | `10-02` | [Bytecode Compiler & Stack-Based Virtual Machine](curriculum/10-compilers/02-bytecode-compiler-stack-vm/README.md) | `10-compilers` | **L3** | `rust` | 105m | `10-01` |
| 96 | `10-03` | [Static Type Checking, Scope Resolution & Type Inference](curriculum/10-compilers/03-type-checking-scope-inference/README.md) | `10-compilers` | **L3** | `rust` | 90m | `10-01` |
| 97 | `10-04` | [Intermediate Representation (SSA) & Core Optimization Passes](curriculum/10-compilers/04-ssa-ir-optimization-passes/README.md) | `10-compilers` | **L3** | `rust` | 105m | `10-02`, `10-03`, `01-04` |
| 98 | `03-03` | [Event Loops, Non-Blocking I/O & Async Runtimes](curriculum/03-systems-os/03-event-loops-async-runtimes/README.md) | `03-systems-os` | **L3** | `rust` | 90m | `03-02` |
| 99 | `03-04` | [CPU Caches, Profiling & 10x Performance Optimization](curriculum/03-systems-os/04-cpu-caches-profiling-optimization/README.md) | `03-systems-os` | **L3** | `rust` | 90m | `03-01`, `01-01` |
| 100 | `03-05` | [Memory Allocators & Garbage Collection](curriculum/03-systems-os/05-memory-allocators-gc/README.md) | `03-systems-os` | **L3** | `rust` | 90m | `03-01` |
| 101 | `07-05` | [Chaos Engineering & Cascading Failure Recovery](curriculum/07-cloud-sre/05-chaos-engineering-cascading-recovery/README.md) | `07-cloud-sre` | **L4** | `go` | 90m | `07-04`, `06-01` |
| 102 | `09-05` | [LLM Inference: KV Cache, Sampling & INT8 Quantization](curriculum/09-ai-systems/05-llm-inference-kv-cache-quantization/README.md) | `09-ai-systems` | **L4** | `python` | 105m | `09-03`, `14-01` |
| 103 | `15-05` | [Local-First Sync Engine: Offline Mutation Queue, Causal Sync & Sequence CRDTs (RGA)](curriculum/15-frontend-crdts/05-local-first-sync-sequence-crdt/README.md) | `15-frontend-crdts` | **L4** | `python` | 105m | `15-01`, `06-02` |
| 104 | `11-03` | [Stream Processing: Event-Time Windowing & Watermarks](curriculum/11-data-streaming/03-stream-processing-windowing-watermarks/README.md) | `11-data-streaming` | **L4** | `go` | 105m | `11-02` |
| 105 | `12-01` | [Lock-Free SPSC Ring Buffer & False-Sharing Benchmarks](curriculum/12-hardware-gpu/01-lockfree-spsc-false-sharing/README.md) | `12-hardware-gpu` | **L3** | `rust` | 90m | `03-04` |
| 106 | `12-02` | [Zero-Copy I/O, `mmap` & Streaming Binary Parsers](curriculum/12-hardware-gpu/02-zero-copy-io-mmap-parsers/README.md) | `12-hardware-gpu` | **L3** | `rust` | 90m | `03-01`, `03-04` |
| 107 | `12-04` | [Data-Oriented Design (AoS vs. SoA) & SIMD Vectorization](curriculum/12-hardware-gpu/04-data-oriented-design-simd/README.md) | `12-hardware-gpu` | **L3** | `rust` | 90m | `03-04` |
| 108 | `12-03` | [GPU Architecture, Roofline Model & Memory-Bound vs. Compute-Bound Kernels](curriculum/12-hardware-gpu/03-gpu-architecture-roofline-model/README.md) | `12-hardware-gpu` | **L4** | `rust` | 105m | `03-04`, `12-01` |
| 109 | `12-05` | [Memory Ordering, Atomic State Machines & Lock-Free MPMC Queues](curriculum/12-hardware-gpu/05-memory-ordering-lockfree-mpmc/README.md) | `12-hardware-gpu` | **L4** | `rust` | 105m | `12-01` |
| 110 | `10-05` | [Developer Tooling: Formatter, Linter & Incremental LSP Server](curriculum/10-compilers/05-formatter-linter-lsp/README.md) | `10-compilers` | **L4** | `rust` | 105m | `10-01`, `10-03` |
| 111 | `04-07` | [Real-Time Protocols & HTTP/3: WebSockets, SSE and QUIC Streams](curriculum/04-networking/07-realtime-http3-quic-framing/README.md) | `04-networking` | **L3** | `go` | 90m | `04-02`, `04-05` |
| 112 | `04-08` | [Socket Limits, IP/NAT & Network Debugging Lab (ss, dig, tcpdump, curl -v)](curriculum/04-networking/08-socket-limits-network-debugging/README.md) | `04-networking` | **L2** | `go` | 75m | `04-01`, `04-03` |
| 113 | `19-01` | [Latency Thresholds & Perceived Performance (100ms / 1s / 10s)](curriculum/19-ux-hci/01-latency-thresholds-perceived-performance/README.md) | `19-ux-hci` | **L2** | `python` | 75m | `00-05`, `15-03` |
| 114 | `19-02` | [Interaction Laws: Fitts's Law, Hick's Law & Working Memory](curriculum/19-ux-hci/02-fitts-hick-interaction-laws/README.md) | `19-ux-hci` | **L2** | `python` | 60m | `15-04` |
| 115 | `19-03` | [Complete UI State Coverage: Empty, Loading, Partial & Error States](curriculum/19-ux-hci/03-ui-state-completeness/README.md) | `19-ux-hci` | **L2** | `python` | 60m | `15-02` |
| 116 | `19-04` | [Accessibility Audit: Contrast, Keyboard Navigation & ARIA](curriculum/19-ux-hci/04-accessibility-audit/README.md) | `19-ux-hci` | **L3** | `python` | 75m | `15-04` |
| 117 | `19-05` | [Developer Experience: Actionable Errors, CLI & API Diagnostics](curriculum/19-ux-hci/05-dx-error-message-linter/README.md) | `19-ux-hci` | **L2** | `python` | 60m | `00-03` |
| 118 | `19-06` | [Usability Instrumentation: Funnels, Rage Clicks & Task Analytics](curriculum/19-ux-hci/06-usability-instrumentation/README.md) | `19-ux-hci` | **L3** | `python` | 75m | `14-03` |
| 119 | `20-01` | [Agentic Coding Loop, Context Engineering & Repo Rules (AGENTS.md)](curriculum/20-agentic-coding/01-context-engineering-repo-rules/README.md) | `20-agentic-coding` | **L1** | `python` | 60m | `00-01`, `00-02` |
| 120 | `20-02` | [Tool Calling, Structured Editing & Safe Execution Sandboxes](curriculum/20-agentic-coding/02-tool-calling-editing-sandboxes/README.md) | `20-agentic-coding` | **L2** | `python` | 75m | `20-01`, `02-01` |
| 121 | `20-03` | [Plan-Execute Workflows, Spec-Driven Loops & Automated Verification Gates](curriculum/20-agentic-coding/03-plan-execute-verification-loops/README.md) | `20-agentic-coding` | **L2** | `python` | 75m | `20-01`, `00-02` |
| 122 | `20-04` | [Skills, MCP Tools & Reusable Agent Customizations](curriculum/20-agentic-coding/04-skills-mcp-customizations/README.md) | `20-agentic-coding` | **L3** | `python` | 90m | `20-02`, `20-03` |
| 123 | `20-05` | [Multi-Agent Delegation, Git Worktrees & Parallel Task Sharding](curriculum/20-agentic-coding/05-multi-agent-worktrees-sharding/README.md) | `20-agentic-coding` | **L3** | `python` | 90m | `20-03`, `02-02` |
| 124 | `20-06` | [Agentic Eval Harnesses, Code Review Automation & Cost/Quality Governance](curriculum/20-agentic-coding/06-agentic-evals-review-governance/README.md) | `20-agentic-coding` | **L4** | `python` | 105m | `20-04`, `20-05`, `09-06` |
