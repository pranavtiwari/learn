# Learning Path by Difficulty Level

Jump directly to the tier that matches your current experience.

## L1 (Foundations)

| ID | Lesson | Track | Language | Est. Time | Summary |
|---|---|---|---|---|---|
| `00-01` | [Clean Code, Modularity & API Design](curriculum/00-foundations/01-clean-code-api-design/README.md) | `00-foundations` | `python` | 60m | Design cohesive Python modules with clear boundary contracts, explicit error models, and composable interfaces. |
| `01-01` | [Complexity, Amortization & Memory Layout](curriculum/01-algorithms/01-complexity-amortization-memory-layout/README.md) | `01-algorithms` | `python` | 60m | Analyze amortized complexity via potential functions and measure how contiguous memory layout beats pointer-heavy structures. |
| `01-02` | [Hash Tables & Robin Hood Hashing](curriculum/01-algorithms/02-robin-hood-hashing/README.md) | `01-algorithms` | `python` | 60m | Build an open-addressing hash map with Robin Hood probing, backward-shift deletion, and dynamic resizing. |
| `00-02` | [Testing Mastery: Unit, Property-Based & Fuzzing](curriculum/00-foundations/02-testing-mastery-property-fuzz/README.md) | `00-foundations` | `python` | 60m | Build deterministic unit suites, stateful property-based invariants, and coverage-guided fuzz harnesses in pure Python. |
| `01-03` | [Trees, Heaps & Priority Queues](curriculum/01-algorithms/03-trees-heaps-priority-queues/README.md) | `01-algorithms` | `python` | 60m | Implement cache-friendly d-ary heaps, indexed priority queues with decrease-key, and balanced ordered trees. |
| `02-01` | [Git Internals from Scratch](curriculum/02-version-control/01-git-internals/README.md) | `02-version-control` | `python` | 60m | Implement a working mini-Git object store (blobs, trees, commits) binary-compatible with real Git. |
| `02-02` | [Branching, Rebasing, Bisect & History Recovery](curriculum/02-version-control/02-branching-rebasing-bisect/README.md) | `02-version-control` | `python` | 60m | Master Git DAG operations programmatically: lowest common ancestors, cherry-picking, interactive rebase planning, and automated bisect. |
| `08-01` | [Hashing, HMAC, Constant-Time & Password KDFs](curriculum/08-cryptography-security/01-hashing-hmac-kdf/README.md) | `08-cryptography-security` | `python` | 60m | Implement constant-time comparison, RFC 2104 HMAC-SHA256 from raw SHA-256, salted PBKDF2 password hashing, and signed expiring tokens. |
| `00-03` | [Debugging, Logging & Root-Cause Analysis](curriculum/00-foundations/03-debugging-logging-rca/README.md) | `00-foundations` | `python` | 60m | Apply structured logging, correlation IDs, and systematic hypothesis-driven debugging to isolate root causes rapidly. |
| `03-01` | [Bits, Memory, Pointers & Binary Serialization](curriculum/03-systems-os/01-bits-memory-binary-serialization/README.md) | `03-systems-os` | `rust` | 60m | Master endianness, struct alignment/padding, varint encoding, and zero-allocation binary wire codecs in Rust. |
| `04-01` | [Sockets, TCP/UDP & Length-Prefixed Framing](curriculum/04-networking/01-sockets-tcp-udp-framing/README.md) | `04-networking` | `go` | 60m | Overcome TCP's byte-stream semantics with length-prefixed framing, partial-read handling, timeouts, and UDP datagram multiplexers. |

## L2 (Builder)

| ID | Lesson | Track | Language | Est. Time | Summary |
|---|---|---|---|---|---|
| `00-04` | [Concurrency: Bounded Queue & Worker Pool](curriculum/00-foundations/04-concurrency-primitives/README.md) | `00-foundations` | `python` | 60m | Build a thread-safe BoundedQueue with condition variables and backpressure, plus a deadlock-free WorkerPool with TaskFuture. |
| `04-02` | [HTTP/1.1 Server from Raw Sockets](curriculum/04-networking/02-http-from-sockets/README.md) | `04-networking` | `go` | 90m | Build an HTTP/1.1 server directly on TCP net.Listener with request parsing, routing (404/405), Content-Length bodies, and keep-alive. |
| `05-01` | [Crash-Safe Write-Ahead Log (WAL)](curriculum/05-storage-systems/01-write-ahead-log/README.md) | `05-storage-systems` | `go` | 75m | Build an append-only Write-Ahead Log with CRC32 checksums, fsync durability, and torn-write tail recovery. |
| `05-02` | [Bitcask Key-Value Store with Compaction](curriculum/05-storage-systems/02-bitcask-kv/README.md) | `05-storage-systems` | `go` | 90m | Build a persistent, crash-safe Bitcask key-value engine with an in-memory KeyDir, tombstones, and atomic log compaction. |
| `09-01` | [Autograd Engine from Scratch](curriculum/09-ai-systems/01-autograd-from-scratch/README.md) | `09-ai-systems` | `python` | 75m | Build a reverse-mode automatic differentiation engine (micrograd-style) and train an MLP from first principles. |
| `09-02` | [Byte-Pair Encoding (BPE) Tokenizer from Scratch](curriculum/09-ai-systems/02-bpe-tokenizer/README.md) | `09-ai-systems` | `python` | 75m | Build a GPT-style byte-level BPE tokenizer (train, encode, decode) with deterministic merge ranking and lossless UTF-8 round-tripping. |
| `08-02` | [Symmetric Encryption, Padding Oracles & AEAD](curriculum/08-cryptography-security/02-symmetric-aead/README.md) | `08-cryptography-security` | `python` | 90m | Implement PKCS#7, CBC mode, a working padding-oracle decryption attack, RFC 8439 ChaCha20, and Encrypt-then-MAC AEAD. |
| `08-03` | [Public-Key Crypto, Diffie-Hellman & Merkle Proofs](curriculum/08-cryptography-security/03-public-key-merkle/README.md) | `08-cryptography-security` | `python` | 75m | Implement safe-prime Diffie-Hellman key exchange, deterministic Schnorr signatures (the algebra behind Ed25519), and domain-separated Merkle proofs. |
| `14-01` | [Floating-Point Survival Guide: Log-Sum-Exp & Softmax Stability](curriculum/14-numerical-quant/01-floating-point-stability/README.md) | `14-numerical-quant` | `python` | 60m | Master IEEE-754 binary64 layout, Kahan compensated summation, Welford's online variance, and numerically stable Log-Sum-Exp / Softmax. |

## L3 (Systems Engineer)

| ID | Lesson | Track | Language | Est. Time | Summary |
|---|---|---|---|---|---|
| `06-03` | [Partitioning & Consistent Hashing](curriculum/06-distributed-systems/03-consistent-hashing/README.md) | `06-distributed-systems` | `go` | 75m | Build a consistent hash ring with virtual nodes, minimal key churn on topology changes, and distinct-node replication lists. |
| `09-03` | [Multi-Head Causal Self-Attention & Transformer Block](curriculum/09-ai-systems/03-transformer-block/README.md) | `09-ai-systems` | `python` | 90m | Build scaled dot-product attention, multi-head causal self-attention, LayerNorm, GELU FFN, and a GPT-style Pre-LN Transformer block in pure Python. |
| `06-02` | [Logical Clocks, Causality & Vector Clocks](curriculum/06-distributed-systems/02-logical-vector-clocks/README.md) | `06-distributed-systems` | `go` | 75m | Build Lamport timestamps, vector clocks, and a Dynamo-style causal key-value store that detects and reconciles concurrent sibling writes. |
| `13-02` | [The Tail at Scale: Hedged Requests & Load Shedding](curriculum/13-simulation-verification/02-tail-at-scale/README.md) | `13-simulation-verification` | `go` | 75m | Tame fan-out tail latency with bounded-budget hedged requests, concurrency load shedding, and partial fan-out results. |

## L4 (Staff / Principal)

| ID | Lesson | Track | Language | Est. Time | Summary |
|---|---|---|---|---|---|
| `06-05` | [Consensus: Raft Leader Election & Log Replication](curriculum/06-distributed-systems/05-raft-consensus/README.md) | `06-distributed-systems` | `go` | 120m | Implement a deterministic Raft consensus state machine with leader election, log conflict repair, and the Figure 8 safety invariant. |
