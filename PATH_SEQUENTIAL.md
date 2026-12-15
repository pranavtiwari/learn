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
| 11 | `03-01` | [Bits, Memory, Pointers & Binary Serialization](curriculum/03-systems-os/01-bits-memory-binary-serialization/README.md) | `03-systems-os` | **L1** | `rust` | 60m | — |
| 12 | `04-01` | [Sockets, TCP/UDP & Length-Prefixed Framing](curriculum/04-networking/01-sockets-tcp-udp-framing/README.md) | `04-networking` | **L1** | `go` | 60m | — |
| 13 | `04-02` | [HTTP/1.1 Server from Raw Sockets](curriculum/04-networking/02-http-from-sockets/README.md) | `04-networking` | **L2** | `go` | 90m | `00-04` |
| 14 | `05-01` | [Crash-Safe Write-Ahead Log (WAL)](curriculum/05-storage-systems/01-write-ahead-log/README.md) | `05-storage-systems` | **L2** | `go` | 75m | `01-02` |
| 15 | `05-02` | [Bitcask Key-Value Store with Compaction](curriculum/05-storage-systems/02-bitcask-kv/README.md) | `05-storage-systems` | **L2** | `go` | 90m | `05-01` |
| 16 | `06-03` | [Partitioning & Consistent Hashing](curriculum/06-distributed-systems/03-consistent-hashing/README.md) | `06-distributed-systems` | **L3** | `go` | 75m | `01-02` |
| 17 | `09-01` | [Autograd Engine from Scratch](curriculum/09-ai-systems/01-autograd-from-scratch/README.md) | `09-ai-systems` | **L2** | `python` | 75m | `01-02` |
| 18 | `09-02` | [Byte-Pair Encoding (BPE) Tokenizer from Scratch](curriculum/09-ai-systems/02-bpe-tokenizer/README.md) | `09-ai-systems` | **L2** | `python` | 75m | `01-02` |
| 19 | `08-02` | [Symmetric Encryption, Padding Oracles & AEAD](curriculum/08-cryptography-security/02-symmetric-aead/README.md) | `08-cryptography-security` | **L2** | `python` | 90m | `08-01` |
| 20 | `08-03` | [Public-Key Crypto, Diffie-Hellman & Merkle Proofs](curriculum/08-cryptography-security/03-public-key-merkle/README.md) | `08-cryptography-security` | **L2** | `python` | 75m | `08-01` |
| 21 | `14-01` | [Floating-Point Survival Guide: Log-Sum-Exp & Softmax Stability](curriculum/14-numerical-quant/01-floating-point-stability/README.md) | `14-numerical-quant` | **L2** | `python` | 60m | `01-02` |
| 22 | `09-03` | [Multi-Head Causal Self-Attention & Transformer Block](curriculum/09-ai-systems/03-transformer-block/README.md) | `09-ai-systems` | **L3** | `python` | 90m | `09-01`, `09-02`, `14-01` |
| 23 | `06-02` | [Logical Clocks, Causality & Vector Clocks](curriculum/06-distributed-systems/02-logical-vector-clocks/README.md) | `06-distributed-systems` | **L3** | `go` | 75m | `01-02` |
| 24 | `13-02` | [The Tail at Scale: Hedged Requests & Load Shedding](curriculum/13-simulation-verification/02-tail-at-scale/README.md) | `13-simulation-verification` | **L3** | `go` | 75m | `06-03` |
| 25 | `06-05` | [Consensus: Raft Leader Election & Log Replication](curriculum/06-distributed-systems/05-raft-consensus/README.md) | `06-distributed-systems` | **L4** | `go` | 120m | `05-01`, `06-02`, `06-03` |
