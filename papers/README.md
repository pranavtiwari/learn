# Annotated Classic Papers Reading Club (30 Papers)

Great engineers read primary sources—not just blog summaries. Every distillation here extracts the **core problem, key mechanisms/math, production failure modes, and takeaway** from a landmark paper and links directly to the hands-on lessons where you build its ideas.

> **Guided Reading Order:** Follow the progressive 6-phase sequence in [**PATH_PAPERS.md**](../PATH_PAPERS.md) (`#01` → `#30`), or browse by topic below.

---

### Phase 1: Foundations, Algorithms & Hardware Sympathy
| # | Paper | Authors & Year | Level | Distillation | Paired Lesson(s) |
|---|---|---|---|---|---|
| `01` | *Out of the Tar Pit* | Moseley & Marks (2006) | L1 | [out-of-the-tar-pit.md](out-of-the-tar-pit.md) | `00-01` |
| `02` | *End-to-End Arguments in System Design* | Saltzer, Reed, Clark (1984) | L1 | [end-to-end-arguments.md](end-to-end-arguments.md) | `04-01`, `06-01`, [`inc-01`](../incidents/01-retry-storm/README.md) |
| `03` | *A Mathematical Theory of Communication* | Claude Shannon (1948) | L2 | [shannon-information-theory.md](shannon-information-theory.md) | `17-01`, [`09-02`](../curriculum/09-ai-systems/02-bpe-tokenizer/README.md) |
| `04` | *An $O(ND)$ Difference Algorithm (Myers Diff)* | Eugene Myers (1986) | L2 | [myers-diff.md](myers-diff.md) | `01-05`, [`02-01`](../curriculum/02-version-control/01-git-internals/README.md) |
| `05` | *What Every Programmer Should Know About Memory* | Ulrich Drepper (2007) | L2 | [what-every-programmer-should-know-about-memory.md](what-every-programmer-should-know-about-memory.md) | [`01-02`](../curriculum/01-algorithms/02-robin-hood-hashing/README.md), `03-04`, `12-01` |
| `06` | *What Every Computer Scientist Should Know About Floating-Point Arithmetic* | David Goldberg (1991) | L2 | [floating-point-arithmetic.md](floating-point-arithmetic.md) | [`14-01`](../curriculum/14-numerical-quant/01-floating-point-stability/README.md), [`09-01`](../curriculum/09-ai-systems/01-autograd-from-scratch/README.md) |

### Phase 2: Storage Engines & Data Systems
| # | Paper | Authors & Year | Level | Distillation | Paired Lesson(s) |
|---|---|---|---|---|---|
| `07` | *Bitcask: A Log-Structured Hash Table* | Sheehy & Smith (2010) | L2 | [bitcask.md](bitcask.md) | [`05-01`](../curriculum/05-storage-systems/01-write-ahead-log/README.md), [`05-02`](../curriculum/05-storage-systems/02-bitcask-kv/README.md) |
| `08` | *The Log-Structured Merge-Tree (LSM-Tree)* | O'Neil et al. (1996) | L3 | [lsm-tree.md](lsm-tree.md) | `05-03` |
| `09` | *A Critique of ANSI SQL Isolation Levels* | Berenson et al. (1995) | L3 | [ansi-sql-isolation-levels.md](ansi-sql-isolation-levels.md) | `05-06` |
| `10` | *Dremel: Interactive Analysis of Web-Scale Datasets* | Melnik et al. (2010) | L3 | [dremel.md](dremel.md) | `11-01` |
| `11` | *Kafka: A Distributed Messaging System for Log Processing* | Kreps, Narkhede, Rao (2011) | L2 | [kafka.md](kafka.md) | `11-02`, [`05-01`](../curriculum/05-storage-systems/01-write-ahead-log/README.md) |

### Phase 3: Distributed Systems & Large-Scale Infrastructure
| # | Paper | Authors & Year | Level | Distillation | Paired Lesson(s) |
|---|---|---|---|---|---|
| `12` | *Time, Clocks, and the Ordering of Events* | Leslie Lamport (1978) | L2 | [lamport-clocks.md](lamport-clocks.md) | [`06-02`](../curriculum/06-distributed-systems/02-logical-vector-clocks/README.md) |
| `13` | *The Google File System (GFS)* | Ghemawat, Gobioff, Leung (2003) | L2 | [gfs.md](gfs.md) | [`05-01`](../curriculum/05-storage-systems/01-write-ahead-log/README.md), `06-04` |
| `14` | *MapReduce: Simplified Data Processing on Large Clusters* | Dean & Ghemawat (2004) | L2 | [mapreduce.md](mapreduce.md) | `11-01`, `16-03` |
| `15` | *Bigtable: A Distributed Storage System for Structured Data* | Chang, Dean, Ghemawat et al. (2006) | L3 | [bigtable.md](bigtable.md) | `05-03`, [`06-03`](../curriculum/06-distributed-systems/03-consistent-hashing/README.md) |
| `16` | *Dynamo: Amazon's Highly Available Key-value Store* | DeCandia et al. (2007) | L3 | [dynamo.md](dynamo.md) | [`06-03`](../curriculum/06-distributed-systems/03-consistent-hashing/README.md), `06-04`, [`06-02`](../curriculum/06-distributed-systems/02-logical-vector-clocks/README.md) |
| `17` | *In Search of an Understandable Consensus Algorithm (Raft)* | Ongaro & Ousterhout (2014) | L4 | [raft.md](raft.md) | [`06-05`](../curriculum/06-distributed-systems/05-raft-consensus/README.md) |
| `18` | *Spanner: Google's Globally-Distributed Database* | Corbett, Dean et al. (2012) | L4 | [spanner.md](spanner.md) | [`06-05`](../curriculum/06-distributed-systems/05-raft-consensus/README.md), `05-06`, `06-06` |
| `19` | *Conflict-Free Replicated Data Types (CRDTs)* | Shapiro et al. (2011) | L3 | [crdts.md](crdts.md) | `15-01`, [`06-02`](../curriculum/06-distributed-systems/02-logical-vector-clocks/README.md) |

### Phase 4: Reliability, Tail Latency & Verification
| # | Paper | Authors & Year | Level | Distillation | Paired Lesson(s) |
|---|---|---|---|---|---|
| `20` | *The Tail at Scale* | Dean & Barroso (2013) | L3 | [the-tail-at-scale.md](the-tail-at-scale.md) | [`13-02`](../curriculum/13-simulation-verification/02-tail-at-scale/README.md), [`inc-01`](../incidents/01-retry-storm/README.md) |
| `21` | *FoundationDB: Unbundled KV & Deterministic Simulation* | Zhou et al. (2021) | L4 | [foundationdb.md](foundationdb.md) | `13-01`, [`06-05`](../curriculum/06-distributed-systems/05-raft-consensus/README.md) |

### Phase 5: Cryptography, Authorization & Security
| # | Paper | Authors & Year | Level | Distillation | Paired Lesson(s) |
|---|---|---|---|---|---|
| `22` | *Keying Hash Functions for Message Authentication (HMAC)* | Bellare, Canetti, Krawczyk (1996) | L1 | [hmac.md](hmac.md) | [`08-01`](../curriculum/08-cryptography-security/01-hashing-hmac-kdf/README.md) |
| `23` | *New Directions in Cryptography* | Diffie & Hellman (1976) | L2 | [diffie-hellman.md](diffie-hellman.md) | [`08-03`](../curriculum/08-cryptography-security/03-public-key-merkle/README.md), [`08-02`](../curriculum/08-cryptography-security/02-symmetric-aead/README.md) |
| `24` | *Reflections on Trusting Trust* | Ken Thompson (1984) | L2 | [trusting-trust.md](trusting-trust.md) | `08-07` |
| `25` | *Zanzibar: Google's Global Authorization System* | Pang et al. (2019) | L3 | [zanzibar.md](zanzibar.md) | `08-05` |

### Phase 6: AI & ML Systems
| # | Paper | Authors & Year | Level | Distillation | Paired Lesson(s) |
|---|---|---|---|---|---|
| `26` | *Deep Residual Learning for Image Recognition (ResNet)* | He et al. (2015) | L2 | [resnet.md](resnet.md) | [`09-01`](../curriculum/09-ai-systems/01-autograd-from-scratch/README.md), [`09-03`](../curriculum/09-ai-systems/03-transformer-block/README.md) |
| `27` | *Attention Is All You Need* | Vaswani et al. (2017) | L3 | [attention-is-all-you-need.md](attention-is-all-you-need.md) | [`09-03`](../curriculum/09-ai-systems/03-transformer-block/README.md), `09-05` |
| `28` | *Scaling Laws & Compute-Optimal LLMs (Chinchilla)* | Kaplan (2020) & Hoffmann (2022) | L3 | [scaling-laws-chinchilla.md](scaling-laws-chinchilla.md) | `09-04` |
| `29` | *FlashAttention: IO-Aware Exact Attention* | Dao et al. (2022) | L4 | [flashattention.md](flashattention.md) | [`09-03`](../curriculum/09-ai-systems/03-transformer-block/README.md), `09-05`, `12-03` |
| `30` | *PagedAttention: Efficient LLM Serving (vLLM)* | Kwon et al. (2023) | L4 | [pagedattention-vllm.md](pagedattention-vllm.md) | `09-05`, `03-02` |
