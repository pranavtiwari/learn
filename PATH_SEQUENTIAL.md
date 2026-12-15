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
| 39 | `08-05` | [AuthN/AuthZ at Scale: OAuth2, JWT Pitfalls & Mini Zanzibar (ReBAC)](curriculum/08-cryptography-security/05-authn-authz-oauth2-zanzibar/README.md) | `08-cryptography-security` | **L2** | `python` | 75m | `08-01`, `08-03` |
| 40 | `14-01` | [Floating-Point Survival Guide: Log-Sum-Exp & Softmax Stability](curriculum/14-numerical-quant/01-floating-point-stability/README.md) | `14-numerical-quant` | **L2** | `python` | 60m | `01-02` |
| 41 | `09-03` | [Multi-Head Causal Self-Attention & Transformer Block](curriculum/09-ai-systems/03-transformer-block/README.md) | `09-ai-systems` | **L3** | `python` | 90m | `09-01`, `09-02`, `14-01` |
| 42 | `14-02` | [Queuing Theory & Little's Law Simulator (M/M/1 & M/M/k)](curriculum/14-numerical-quant/02-queuing-theory-littles-law/README.md) | `14-numerical-quant` | **L2** | `python` | 75m | `14-01` |
| 43 | `14-03` | [Experimentation & A/B Testing Evaluator (Power, Peeking & p-Values)](curriculum/14-numerical-quant/03-ab-testing-experimentation/README.md) | `14-numerical-quant` | **L2** | `python` | 75m | `14-01` |
| 44 | `06-02` | [Logical Clocks, Causality & Vector Clocks](curriculum/06-distributed-systems/02-logical-vector-clocks/README.md) | `06-distributed-systems` | **L3** | `go` | 75m | `01-02` |
| 45 | `13-02` | [The Tail at Scale: Hedged Requests & Load Shedding](curriculum/13-simulation-verification/02-tail-at-scale/README.md) | `13-simulation-verification` | **L3** | `go` | 75m | `06-03` |
| 46 | `06-05` | [Consensus: Raft Leader Election & Log Replication](curriculum/06-distributed-systems/05-raft-consensus/README.md) | `06-distributed-systems` | **L4** | `go` | 120m | `05-01`, `06-02`, `06-03` |
| 47 | `05-07` | [SQL Mastery, Composite Indexes & Query Plan Optimization](curriculum/05-storage-systems/07-sql-mastery-query-optimization/README.md) | `05-storage-systems` | **L2** | `go` | 75m | `05-04` |
| 48 | `09-04` | [Training Loops, AdamW & Tiny Language Model](curriculum/09-ai-systems/04-training-loops-adamw-tiny-lm/README.md) | `09-ai-systems` | **L3** | `python` | 90m | `09-03` |
| 49 | `14-04` | [Monte Carlo Simulation, Variance Reduction & Tail-Risk Estimation](curriculum/14-numerical-quant/04-monte-carlo-variance-reduction/README.md) | `14-numerical-quant` | **L3** | `python` | 75m | `14-01` |
| 50 | `14-05` | [Numerical Linear Algebra & Optimization (LU/Cholesky, SVD & Gradient Methods)](curriculum/14-numerical-quant/05-numerical-linalg-optimization/README.md) | `14-numerical-quant` | **L3** | `python` | 90m | `14-01` |
| 51 | `09-06` | [Deterministic Evals, RAG & Sandboxed Tool-Calling Agents](curriculum/09-ai-systems/06-deterministic-evals-rag-agents/README.md) | `09-ai-systems` | **L3** | `python` | 75m | `01-06`, `09-02` |
| 52 | `09-07` | [AI Safety: Prompt-Injection Defenses & Sandboxed Tool Permissions](curriculum/09-ai-systems/07-ai-safety-prompt-injection-sandboxing/README.md) | `09-ai-systems` | **L3** | `python` | 75m | `09-06`, `08-07` |
| 53 | `05-06` | [Transactions, ACID & Snapshot Isolation (MVCC)](curriculum/05-storage-systems/06-transactions-acid-mvcc/README.md) | `05-storage-systems` | **L4** | `go` | 120m | `05-03`, `05-04` |
| 54 | `06-06` | [Distributed Transactions (2PC) & Outbox Pattern](curriculum/06-distributed-systems/06-distributed-transactions-2pc-outbox/README.md) | `06-distributed-systems` | **L4** | `go` | 105m | `06-05`, `05-01` |
| 55 | `13-01` | [Deterministic Simulation Testing (Seeded Fault-Injecting Network & Clock)](curriculum/13-simulation-verification/01-deterministic-simulation-testing/README.md) | `13-simulation-verification` | **L4** | `go` | 105m | `06-02`, `06-05` |
| 56 | `13-05` | [Linearizability Checking & Jepsen-Style Fault Harnesses](curriculum/13-simulation-verification/05-linearizability-jepsen-harnesses/README.md) | `13-simulation-verification` | **L4** | `go` | 105m | `13-01`, `06-05` |
