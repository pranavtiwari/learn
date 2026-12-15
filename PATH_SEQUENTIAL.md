# Sequential Learning Path

Follow these lessons in order for a curated, end-to-end journey from core foundations to distributed systems and AI from scratch.

> Tip: Run `./learn next` at any time to see the next unlocked lesson based on your progress.

| # | ID | Lesson | Track | Level | Language | Est. Time | Prerequisites |
|---|---|---|---|---|---|---|---|
| 1 | `01-02` | [Hash Tables & Robin Hood Hashing](curriculum/01-algorithms/02-robin-hood-hashing/README.md) | `01-algorithms` | **L1** | `python` | 60m | — |
| 2 | `02-01` | [Git Internals from Scratch](curriculum/02-version-control/01-git-internals/README.md) | `02-version-control` | **L1** | `python` | 60m | — |
| 3 | `08-01` | [Hashing, HMAC, Constant-Time & Password KDFs](curriculum/08-cryptography-security/01-hashing-hmac-kdf/README.md) | `08-cryptography-security` | **L1** | `python` | 60m | — |
| 4 | `00-04` | [Concurrency: Bounded Queue & Worker Pool](curriculum/00-foundations/04-concurrency-primitives/README.md) | `00-foundations` | **L2** | `python` | 60m | `01-02` |
| 5 | `04-02` | [HTTP/1.1 Server from Raw Sockets](curriculum/04-networking/02-http-from-sockets/README.md) | `04-networking` | **L2** | `go` | 90m | `00-04` |
| 6 | `05-01` | [Crash-Safe Write-Ahead Log (WAL)](curriculum/05-storage-systems/01-write-ahead-log/README.md) | `05-storage-systems` | **L2** | `go` | 75m | `01-02` |
| 7 | `05-02` | [Bitcask Key-Value Store with Compaction](curriculum/05-storage-systems/02-bitcask-kv/README.md) | `05-storage-systems` | **L2** | `go` | 90m | `05-01` |
| 8 | `06-03` | [Partitioning & Consistent Hashing](curriculum/06-distributed-systems/03-consistent-hashing/README.md) | `06-distributed-systems` | **L3** | `go` | 75m | `01-02` |
| 9 | `09-01` | [Autograd Engine from Scratch](curriculum/09-ai-systems/01-autograd-from-scratch/README.md) | `09-ai-systems` | **L2** | `python` | 75m | `01-02` |
| 10 | `09-02` | [Byte-Pair Encoding (BPE) Tokenizer from Scratch](curriculum/09-ai-systems/02-bpe-tokenizer/README.md) | `09-ai-systems` | **L2** | `python` | 75m | `01-02` |
| 11 | `08-02` | [Symmetric Encryption, Padding Oracles & AEAD](curriculum/08-cryptography-security/02-symmetric-aead/README.md) | `08-cryptography-security` | **L2** | `python` | 90m | `08-01` |
| 12 | `08-03` | [Public-Key Crypto, Diffie-Hellman & Merkle Proofs](curriculum/08-cryptography-security/03-public-key-merkle/README.md) | `08-cryptography-security` | **L2** | `python` | 75m | `08-01` |
| 13 | `14-01` | [Floating-Point Survival Guide: Log-Sum-Exp & Softmax Stability](curriculum/14-numerical-quant/01-floating-point-stability/README.md) | `14-numerical-quant` | **L2** | `python` | 60m | `01-02` |
| 14 | `09-03` | [Multi-Head Causal Self-Attention & Transformer Block](curriculum/09-ai-systems/03-transformer-block/README.md) | `09-ai-systems` | **L3** | `python` | 90m | `09-01`, `09-02`, `14-01` |
| 15 | `06-02` | [Logical Clocks, Causality & Vector Clocks](curriculum/06-distributed-systems/02-logical-vector-clocks/README.md) | `06-distributed-systems` | **L3** | `go` | 75m | `01-02` |
| 16 | `13-02` | [The Tail at Scale: Hedged Requests & Load Shedding](curriculum/13-simulation-verification/02-tail-at-scale/README.md) | `13-simulation-verification` | **L3** | `go` | 75m | `06-03` |
| 17 | `06-05` | [Consensus: Raft Leader Election & Log Replication](curriculum/06-distributed-systems/05-raft-consensus/README.md) | `06-distributed-systems` | **L4** | `go` | 120m | `05-01`, `06-02`, `06-03` |
