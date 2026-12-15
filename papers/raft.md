# Paper Distillation: *In Search of an Understandable Consensus Algorithm (Raft)*

**Authors:** Diego Ongaro & John Ousterhout (*USENIX ATC*, 2014)  
**Paired Lessons:** `06-05` (Raft Consensus), `05-01` (Write-Ahead Log)

---

## 1. The Core Problem

How do you keep a replicated state machine (like etcd, Consul, or a metadata coordinator) consistent across $2f + 1$ servers when machines crash, restart, and experience network partitions?

Paxos solved this decades ago, but Single-Decree Paxos is famously subtle to extend into a multi-step replicated log (Multi-Paxos). Raft achieves **identical safety and fault tolerance** by decomposing consensus into three clean, separable subproblems.

---

## 2. Raft's Three Subproblems

1. **Leader Election (Terms & Randomized Timeouts):**
   - Time is divided into monotonically increasing **Terms** (logical clocks).
   - Every server is `Follower`, `Candidate`, or `Leader`.
   - If a follower hears no heartbeat within a randomized election timeout (e.g., 150–300 ms), it increments its `currentTerm`, votes for itself, and requests votes.
   - **Election Restriction:** A candidate only wins a vote if its log is *at least as up-to-date* as the voter's log (higher last term, or same term + $\ge$ length).
2. **Log Replication:**
   - Clients send writes only to the Leader.
   - Leader appends the entry to its WAL and sends `AppendEntries(prevLogIndex, prevLogTerm, entries...)`.
   - Followers reject if `(prevLogIndex, prevLogTerm)` doesn't match (forcing the leader to walk `nextIndex` backward until prefixes match, then overwrite conflicting suffixes).
   - Once a **majority** has durably written the entry (from the leader's current term), it is **committed** and applied to the state machine.
3. **Safety Invariant (The Crucial Subtlety — Figure 8):**
   - A leader **never** marks entries from a *previous* term as committed purely by counting replicas! It only commits entries from its *current* term by majority; older entries are then committed indirectly by the **Log Matching Property**.

---

## 3. Engineer's Takeaway
> Consensus requires a **WAL (`fsync` before replying to RPCs!)**, **strict majority quorums** ($\lfloor N/2 \rfloor + 1$), and **monotonic terms** to fence stale leaders. Without persistent `currentTerm` and `votedFor`, a rebooted node can vote twice in the same term and cause split-brain!
