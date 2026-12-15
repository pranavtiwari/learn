# Annotated Classic Papers Reading Club

Great engineers read primary sources—not just blog summaries. Each distillation here extracts the **core mechanism, math, production trade-offs, and failure modes** from a landmark paper and links directly to the hands-on lessons where you build its ideas.

| Paper | Authors & Year | Core Idea | Distillation | Paired Lesson(s) |
|---|---|---|---|---|
| *The Tail at Scale* | Dean & Barroso (2013) | Why p99 latency dominates fan-out systems & how hedged requests tame it | [the-tail-at-scale.md](the-tail-at-scale.md) | `13-02`, `06-01`, `inc-01` |
| *In Search of an Understandable Consensus Algorithm (Raft)* | Ongaro & Ousterhout (2014) | Decomposing consensus into Leader Election, Log Replication & Safety | [raft.md](raft.md) | `06-05` |
| *Attention Is All You Need* | Vaswani et al. (2017) | Replacing recurrence with parallel Scaled Dot-Product Self-Attention | [attention-is-all-you-need.md](attention-is-all-you-need.md) | `09-03`, `09-05` |

### Planned Additions
- *Dynamo: Amazon's Highly Available Key-value Store* (DeCandia et al., 2007) → paired with `06-03`, `06-04`
- *The Log-Structured Merge-Tree (LSM-Tree)* (O'Neil et al., 1996) → paired with `05-03`
- *Reflections on Trusting Trust* (Ken Thompson, 1984) → paired with `08-07`
