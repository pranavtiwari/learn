# Paper Reading Sequence Track (30 Landmark Papers)

> **Philosophy:** Great engineers don't just use abstractions—they understand the primary sources that invented them. Follow these 30 1-page distillations in sequence to build a unified mental model across software craft, hardware, storage, distributed consensus, security, and modern AI systems.

```mermaid
flowchart LR
    P1["Phase 1: Foundations & Hardware<br/>(#01–#06 · L1–L2)"] --> P2["Phase 2: Storage & Data Engines<br/>(#07–#11 · L2–L3)"]
    P2 --> P3["Phase 3: Distributed Systems<br/>(#12–#19 · L2–L4)"]
    P3 --> P4["Phase 4: Reliability & Verification<br/>(#20–#21 · L3–L4)"]
    P1 --> P5["Phase 5: Cryptography & Security<br/>(#22–#25 · L1–L3)"]
    P1 --> P6["Phase 6: AI & ML Systems<br/>(#26–#30 · L2–L4)"]
```

> **Quick-Start 6-Paper Core** *(short on time? read 1 from each pillar first):*  
> `#02` [End-to-End Arguments](papers/end-to-end-arguments.md) → `#07` [Bitcask](papers/bitcask.md) → `#12` [Lamport Clocks](papers/lamport-clocks.md) → `#20` [The Tail at Scale](papers/the-tail-at-scale.md) → `#24` [Trusting Trust](papers/trusting-trust.md) → `#27` [Attention Is All You Need](papers/attention-is-all-you-need.md)

> **How to Read Each Paper (The 3-Pass Method, adapted from Keshav):**  
> **Pass 1 (10 min):** Read our 1-page distillation + the paper's abstract/section headings.  
> **Pass 2 (30 min):** Read the full original paper, focusing on architecture diagrams, invariants, and assumptions (skip dense proofs).  
> **Pass 3 (Hands-On):** Open the **Paired Lesson** and implement the core mechanism yourself!

---

## Phase 1: Foundations, Algorithms & Hardware Sympathy (`#01`–`#06`)
*Before scaling across machines, master complexity, caching, numeric stability, and how systems layers interact.*

- [ ] **#01** — [Out of the Tar Pit](papers/out-of-the-tar-pit.md) *(Moseley & Marks, 2006 · L1 · ~25m)*  
  Why accidental complexity from mutable state destroys codebases—and how to keep a clean functional core. *(Pairs with: `00-01`)*
- [ ] **#02** — [End-to-End Arguments in System Design](papers/end-to-end-arguments.md) *(Saltzer, Reed, Clark, 1984 · L1 · ~30m)*  
  Where reliability, checksums, and idempotency truly belong in a layered architecture. *(Pairs with: `04-01`, `06-01`, [`inc-01`](incidents/01-retry-storm/README.md))*
- [ ] **#03** — [A Mathematical Theory of Communication](papers/shannon-information-theory.md) *(Shannon, 1948 · L2 · ~35m)*  
  Entropy, lossless compression limits, cross-entropy loss, and noisy channel capacity. *(Pairs with: `17-01`, [`09-02`](curriculum/09-ai-systems/02-bpe-tokenizer/README.md))*
- [ ] **#04** — [An $O(ND)$ Difference Algorithm (Myers Diff)](papers/myers-diff.md) *(Myers, 1986 · L2 · ~30m)*  
  The shortest-edit-script diagonal search powering `git diff`. *(Pairs with: `01-05`, [`02-01`](curriculum/02-version-control/01-git-internals/README.md))*
- [ ] **#05** — [What Every Programmer Should Know About Memory](papers/what-every-programmer-should-know-about-memory.md) *(Drepper, 2007 · L2 · ~45m)*  
  64-byte cache lines, pointer chasing vs. contiguous arrays, false sharing, and TLBs. *(Pairs with: [`01-02`](curriculum/01-algorithms/02-robin-hood-hashing/README.md), `03-04`, `12-01`)*
- [ ] **#06** — [What Every Computer Scientist Should Know About Floating-Point Arithmetic](papers/floating-point-arithmetic.md) *(Goldberg, 1991 · L2 · ~35m)*  
  IEEE-754 rounding, catastrophic cancellation, Welford variance, and Log-Sum-Exp. *(Pairs with: [`14-01`](curriculum/14-numerical-quant/01-floating-point-stability/README.md), [`09-01`](curriculum/09-ai-systems/01-autograd-from-scratch/README.md))*

---

## Phase 2: Storage Engines & Data Systems (`#07`–`#11`)
*How bits survive power loss on disk and scale to petabyte analytics.*

- [ ] **#07** — [Bitcask: A Log-Structured Hash Table](papers/bitcask.md) *(Sheehy & Smith, 2010 · L2 · ~25m)*  
  Sequential appends + in-memory KeyDir for $O(1)$ single-seek reads and segmented compaction. *(Pairs with: [`05-01`](curriculum/05-storage-systems/01-write-ahead-log/README.md), [`05-02`](curriculum/05-storage-systems/02-bitcask-kv/README.md))*
- [ ] **#08** — [The Log-Structured Merge-Tree (LSM-Tree)](papers/lsm-tree.md) *(O'Neil et al., 1996 · L3 · ~40m)*  
  Memtables, SSTables, Bloom filters, and write/read/space amplification trade-offs. *(Pairs with: `05-03`)*
- [ ] **#09** — [A Critique of ANSI SQL Isolation Levels](papers/ansi-sql-isolation-levels.md) *(Berenson et al., 1995 · L3 · ~40m)*  
  Snapshot Isolation (MVCC), lost updates, and why write skew breaks `REPEATABLE READ`. *(Pairs with: `05-06`)*
- [ ] **#10** — [Dremel: Interactive Analysis of Web-Scale Datasets](papers/dremel.md) *(Melnik et al., 2010 · L3 · ~35m)*  
  Columnar repetition/definition levels and predicate pushdown—the birth of Apache Parquet. *(Pairs with: `11-01`)*
- [ ] **#11** — [Kafka: A Distributed Messaging System for Log Processing](papers/kafka.md) *(Kreps, Narkhede, Rao, 2011 · L2 · ~30m)*  
  Partitioned commit logs, pull offsets, OS page-cache reliance, and `sendfile` zero-copy. *(Pairs with: `11-02`, [`05-01`](curriculum/05-storage-systems/01-write-ahead-log/README.md))*

---

## Phase 3: Distributed Systems & Large-Scale Infrastructure (`#12`–`#19`)
*Time, causality, partitioning, replication, consensus, and global transactions.*

- [ ] **#12** — [Time, Clocks, and the Ordering of Events](papers/lamport-clocks.md) *(Lamport, 1978 · L2 · ~30m)*  
  Happens-before causality, Lamport logical clocks, and why wall clocks lie. *(Pairs with: [`06-02`](curriculum/06-distributed-systems/02-logical-vector-clocks/README.md))*
- [ ] **#13** — [The Google File System (GFS)](papers/gfs.md) *(Ghemawat, Gobioff, Leung, 2003 · L2 · ~35m)*  
  Decoupling control plane from data plane and treating commodity failure as normal. *(Pairs with: [`05-01`](curriculum/05-storage-systems/01-write-ahead-log/README.md), `06-04`)*
- [ ] **#14** — [MapReduce: Simplified Data Processing on Large Clusters](papers/mapreduce.md) *(Dean & Ghemawat, 2004 · L2 · ~30m)*  
  Data-local parallel compute, re-execution fault tolerance, and backup tasks for stragglers. *(Pairs with: `11-01`, `16-03`)*
- [ ] **#15** — [Bigtable: A Distributed Storage System for Structured Data](papers/bigtable.md) *(Chang, Dean, Ghemawat et al., 2006 · L3 · ~40m)*  
  Sorted tablets, Chubby leases, and shared SSTable storage on GFS. *(Pairs with: `05-03`, [`06-03`](curriculum/06-distributed-systems/03-consistent-hashing/README.md))*
- [ ] **#16** — [Dynamo: Amazon's Highly Available Key-value Store](papers/dynamo.md) *(DeCandia et al., 2007 · L3 · ~40m)*  
  Consistent hashing with vnodes, `(N, R, W)` quorums, sloppy quorums, and vector clocks. *(Pairs with: [`06-03`](curriculum/06-distributed-systems/03-consistent-hashing/README.md), `06-04`, [`06-02`](curriculum/06-distributed-systems/02-logical-vector-clocks/README.md))*
- [ ] **#17** — [In Search of an Understandable Consensus Algorithm (Raft)](papers/raft.md) *(Ongaro & Ousterhout, 2014 · L4 · ~45m)*  
  Leader election, log replication, monotonic terms, and Figure 8 commit safety. *(Pairs with: [`06-05`](curriculum/06-distributed-systems/05-raft-consensus/README.md))*
- [ ] **#18** — [Spanner: Google's Globally-Distributed Database](papers/spanner.md) *(Corbett, Dean et al., 2012 · L4 · ~45m)*  
  TrueTime uncertainty intervals, commit wait, Paxos + 2PC, and lock-free global reads. *(Pairs with: [`06-05`](curriculum/06-distributed-systems/05-raft-consensus/README.md), `05-06`, `06-06`)*
- [ ] **#19** — [Conflict-Free Replicated Data Types (CRDTs)](papers/crdts.md) *(Shapiro et al., 2011 · L3 · ~35m)*  
  Commutative, associative, idempotent merge rules for local-first and offline sync. *(Pairs with: `15-01`, [`06-02`](curriculum/06-distributed-systems/02-logical-vector-clocks/README.md))*

---

## Phase 4: Reliability, Tail Latency & Verification (`#20`–`#21`)
*How principal engineers tame p99 tails and catch 1-in-a-million distributed bugs before production.*

- [ ] **#20** — [The Tail at Scale](papers/the-tail-at-scale.md) *(Dean & Barroso, 2013 · L3 · ~30m)*  
  Why fan-out amplifies p99 latency and how hedged/tied requests eliminate stragglers. *(Pairs with: [`13-02`](curriculum/13-simulation-verification/02-tail-at-scale/README.md), [`inc-01`](incidents/01-retry-storm/README.md))*
- [ ] **#21** — [FoundationDB: Unbundled KV & Deterministic Simulation](papers/foundationdb.md) *(Zhou et al., 2021 · L4 · ~45m)*  
  Abstracting clocks, I/O, and RNGs to replay years of distributed chaos deterministically. *(Pairs with: `13-01`, [`06-05`](curriculum/06-distributed-systems/05-raft-consensus/README.md))*

---

## Phase 5: Cryptography, Authorization & Security (`#22`–`#25`)
*Building systems that hold up under active adversaries and supply-chain threats.*

- [ ] **#22** — [Keying Hash Functions for Message Authentication (HMAC)](papers/hmac.md) *(Bellare, Canetti, Krawczyk, 1996 · L1 · ~25m)*  
  Why `H(key || msg)` breaks via length extension and how nested `ipad`/`opad` fixes it. *(Pairs with: [`08-01`](curriculum/08-cryptography-security/01-hashing-hmac-kdf/README.md))*
- [ ] **#23** — [New Directions in Cryptography](papers/diffie-hellman.md) *(Diffie & Hellman, 1976 · L2 · ~30m)*  
  Public-key cryptography, Diffie–Hellman key exchange, and forward secrecy. *(Pairs with: [`08-03`](curriculum/08-cryptography-security/03-public-key-merkle/README.md), [`08-02`](curriculum/08-cryptography-security/02-symmetric-aead/README.md))*
- [ ] **#24** — [Reflections on Trusting Trust](papers/trusting-trust.md) *(Ken Thompson, 1984 · L2 · ~20m)*  
  Self-reproducing compiler trojans and why reproducible, verified build chains matter. *(Pairs with: `08-07`)*
- [ ] **#25** — [Zanzibar: Google's Global Authorization System](papers/zanzibar.md) *(Pang et al., 2019 · L3 · ~35m)*  
  ReBAC permission graphs, Leopard group indexes, and `Zookies` against stale revocation. *(Pairs with: `08-05`)*

---

## Phase 6: AI & ML Systems (`#26`–`#30`)
*From gradient flow in deep nets to GPU memory-hierarchy-aware training and serving.*

- [ ] **#26** — [Deep Residual Learning (ResNet)](papers/resnet.md) *(He et al., 2015 · L2 · ~25m)*  
  Why `x + F(x)` identity shortcuts create gradient highways across deep stacks. *(Pairs with: [`09-01`](curriculum/09-ai-systems/01-autograd-from-scratch/README.md), [`09-03`](curriculum/09-ai-systems/03-transformer-block/README.md))*
- [ ] **#27** — [Attention Is All You Need](papers/attention-is-all-you-need.md) *(Vaswani et al., 2017 · L3 · ~35m)*  
  Scaled dot-product self-attention, causal masking, and multi-head projections. *(Pairs with: [`09-03`](curriculum/09-ai-systems/03-transformer-block/README.md), `09-05`)*
- [ ] **#28** — [Scaling Laws & Compute-Optimal LLMs (Chinchilla)](papers/scaling-laws-chinchilla.md) *(Kaplan, 2020 & Hoffmann, 2022 · L3 · ~35m)*  
  $C \approx 6ND$, power-law predictability, and balancing training vs. inference budgets. *(Pairs with: `09-04`)*
- [ ] **#29** — [FlashAttention: IO-Aware Exact Attention](papers/flashattention.md) *(Dao et al., 2022 · L4 · ~45m)*  
  Tiling attention into GPU SRAM via online softmax rescaling to bypass HBM bottlenecks. *(Pairs with: [`09-03`](curriculum/09-ai-systems/03-transformer-block/README.md), `09-05`, `12-03`)*
- [ ] **#30** — [PagedAttention: Efficient LLM Serving (vLLM)](papers/pagedattention-vllm.md) *(Kwon et al., 2023 · L4 · ~40m)*  
  Applying OS virtual memory paging and Copy-on-Write to eliminate KV-cache fragmentation. *(Pairs with: `09-05`, `03-02`)*
