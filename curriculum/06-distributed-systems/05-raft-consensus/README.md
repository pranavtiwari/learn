# Lesson 06-05: Consensus: Raft Leader Election & Log Replication

**Track:** `06-distributed-systems` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 120 min

**Paired Paper:** [*In Search of an Understandable Consensus Algorithm (Raft)*](../../../papers/raft.md) (Ongaro & Ousterhout, USENIX ATC 2014)

---

## 1. Why This Matters

Distributed coordination engines (`etcd`, `Consul`, CockroachDB Multi-Raft ranges, Kafka KRaft) rely on **replicated state machines**: if every non-faulty node applies the exact same sequence of commands in the exact same order, the cluster behaves like a single fault-tolerant machine even across crashes, restarts, and network partitions.

Before Raft, Multi-Paxos was notorious for leaving critical implementation details—log gap repair, leader handoff, and configuration changes—under-specified, turning textbook pseudocode into years of subtle production bugs. Raft decomposes consensus into three orthogonal mechanisms—**leader election**, **log replication**, and **safety restrictions**—so every invariant can be reasoned about and tested directly.

In this L4 lesson, you will build the **core Raft consensus state machine** as a pure deterministic module driven by `Tick()` and `Step(msg)` rather than hidden goroutines and sockets. That "Sans-I/O" design is the exact architecture used by `etcd/raft` and FoundationDB's deterministic simulation testing: because the state machine has no timers or clocks of its own, tests can freeze time, reorder packets, split networks into arbitrary partitions, and reproduce a 100-step Figure 8 consensus bug on every single run.

---

## 2. Core Mental Model

### Deterministic Sans-I/O State Machine

Each `Node` interacts with the outside world solely through three boundaries:
- **`Tick()`** advances logical time by 1 unit (triggering follower/candidate election timeouts or leader heartbeat broadcasts).
- **`Step(msg)`** handles a single inbound `MsgRequestVote`, `MsgRequestVoteResp`, `MsgAppendEntries`, or `MsgAppendEntriesResp`.
- **`DrainMessages()`** pops outbound `Message` structs queued in the node's outbox for the network simulator to deliver, drop, or delay.

```text
  electionElapsed >= electionTimeout          receives majority votes
  ┌──────────────┐                           ┌───────────────────────┐
  ▼              │                           ▼                       │
Follower ──► Candidate ──────────────────► Leader ──► Propose / Tick()
  ▲              │                           │            │
  └──────────────┴───────────────────────────┘            ▼
       discovers msg.Term > CurrentTerm          AppendEntries(prevIdx, prevTerm, entries, leaderCommit)
                                                          │
                                                          ▼
                                       matchIndex[p] >= N for majority && Log[N].Term == CurrentTerm
                                                          │
                                                          ▼
                                                    CommitIndex = N
```

### Three Safety Pillars (Raft Figure 2 & Figure 8)

#### 1. Election Safety & Term Fencing
Logical **terms** act as monotonic fencing epochs:
- **Higher term wins immediately:** On *any* incoming message with `msg.Term > CurrentTerm`, a node (even a Leader or Candidate) immediately reverts to `Follower`, sets `CurrentTerm = msg.Term`, resets `VotedFor = -1` and `LeaderID = -1`, and then processes the message in its new follower role.
- **Stale terms rejected:** Any RPC with `msg.Term < CurrentTerm` is rejected (`VoteGranted: false` or `Success: false`) with `Term: CurrentTerm`; stale RPC responses (`msg.Term < CurrentTerm`) are ignored.
- **One vote per term + log completeness check:** A node grants `VoteGranted: true` only if `VotedFor == -1 || VotedFor == msg.From` **and** the candidate's log is at least as up-to-date as the voter's:
  ```text
  candidateMoreUpToDate = (msg.LastLogTerm > lastTerm) ||
                          (msg.LastLogTerm == lastTerm && msg.LastLogIndex >= lastIndex)
  ```
  Wait: why compare `LastLogTerm` before `LastLogIndex`? Because a candidate with a shorter log from a *newer* term may have overwritten stale uncommitted entries from an older term; Raft's Election Safety guarantees any leader elected in term $T$ already holds every entry committed in terms $< T$.

#### 2. Log Matching & Safe Conflict Repair
`Log[0]` holds a sentinel `{Term: 0}` so Raft's 1-based log indices map directly to Go slice indices (`LastLogIndex() == len(Log) - 1`). When a follower receives `MsgAppendEntries`:
1. If `msg.Term >= CurrentTerm`, step down/stay `Follower`, record `LeaderID = msg.From`, and reset `electionElapsed = 0`.
2. Check prefix match: if `msg.PrevLogIndex > LastLogIndex()` or `Log[msg.PrevLogIndex].Term != msg.PrevLogTerm`, reply `Success: false` (so the leader decrements `nextIndex[follower]` and retries earlier).
3. If `PrevLogIndex` matches, walk `msg.Entries` starting at `idx = msg.PrevLogIndex + 1`:
   - **Only truncate** `Log[:idx]` if an existing entry at `idx` has a **conflicting term** (`Log[idx].Term != entry.Term`), then append remaining incoming entries.
   - **Never** truncate a longer matching suffix just because a heartbeat or reordered `AppendEntries` carried fewer entries!
4. Advance `CommitIndex = min(msg.LeaderCommit, LastLogIndex())` if `msg.LeaderCommit > CommitIndex`.

#### 3. The Figure 8 Commit Invariant

Consider Raft's famous Figure 8 trap:
1. Leader `S1` (term 2) replicates entry `e` at index `2` to one follower (`2/5` nodes), then crashes.
2. `S5` (term 3) wins an election among `{S3, S4, S5}` and appends entry `f` at index `2` (term 3) locally, then crashes.
3. `S1` recovers in term 4, wins election, and replicates term-2 entry `e` at index `2` to a majority (`3/5` nodes), *before* committing any term-4 entry—and then crashes!
4. If `S1` had marked term-2 entry `e` committed just by counting replicas, `S5` could still win term 5 (because `S5`'s `LastLogTerm = 3 > 2` on `{S2, S3, S4}`) and **overwrite** a committed entry!

**Rule:** A leader **never** commits entries from a previous term directly by counting replicas. It advances `CommitIndex = N` only when `N > CommitIndex`, `Log[N].Term == CurrentTerm`, and a strict majority ($\lfloor P/2 \rfloor + 1$) of cluster members (including the leader itself) have `matchIndex[p] >= N`. Once a term-$T$ entry commits, Log Matching indirectly commits all earlier entries.

### Failure Modes & Edge Cases

- **Single-node cluster (`len(Peers) == 1`):** Starting an election grants self-vote immediately, reaches majority `1`, and promotes to `Leader` without waiting for external responses.
- **Candidate discovers current leader:** Receiving `MsgAppendEntries` with `msg.Term >= CurrentTerm` while `Candidate` must demote back to `Follower`, set `LeaderID = msg.From`, and reset `electionElapsed`.
- **Duplicate / out-of-order `MsgRequestVoteResp`:** Store votes in `votes map[int]bool` keyed by `msg.From` so duplicate vote responses do not double-count toward majority.
- **Heartbeat vs. replication slice aliasing:** Always copy `Entries` when sending or appending so mutating/truncating `Log` later never corrupts queued `Message` slices.
- **Non-leader `Propose`:** Only a `Leader` may accept commands; Followers and Candidates return `(0, 0, false)`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 06-05
```

Open `work/06-05/raft.go` (package `raft`) and implement `Node` (constructors and helpers `NewNode`, `LastLogIndex`, `LastLogTerm`, `ResetElectionTimeout`, `DrainMessages`, and `CommittedEntries` are provided):

1. **`(n *Node) Tick()`** — increments `electionElapsed` for `Follower`/`Candidate` (starting a new election—incrementing `CurrentTerm`, voting for self, resetting `electionElapsed`, and broadcasting `MsgRequestVote` to peers—when `electionElapsed >= electionTimeout`). For `Leader`, increments `heartbeatElapsed` and broadcasts `MsgAppendEntries` (or empty heartbeats) when `heartbeatElapsed >= heartbeatInterval`.
2. **`(n *Node) Step(msg Message)`** — implements term fencing (`msg.Term > CurrentTerm`), `MsgRequestVote` (log up-to-date check + single vote per term), `MsgRequestVoteResp` (majority check -> become `Leader`, initialize `nextIndex` / `matchIndex`, broadcast initial heartbeat), `MsgAppendEntries` (prefix check, safe conflict-only truncation, `CommitIndex` update), and `MsgAppendEntriesResp` (advance `matchIndex`/`nextIndex` on success, decrement `nextIndex` on rejection, and advance `CommitIndex` obeying Figure 8).
3. **`(n *Node) Propose(cmd any) (index int, term int, isLeader bool)`** — appends `{Term: CurrentTerm, Command: cmd}` on the `Leader` (updating self `matchIndex`/`nextIndex`) and replicates to peers; returns `(0, 0, false)` if not `Leader`.

Run the automated test suite (covering elections, split votes, partitions, log conflict repair, and Figure 8 safety) and benchmarks:
```bash
./learn test 06-05
./learn bench 06-05
```

---

## 4. Further Reading
- [Paper Distillation: Raft](../../../papers/raft.md)
- Diego Ongaro & John Ousterhout, [*In Search of an Understandable Consensus Algorithm*](https://raft.github.io/raft.pdf) (USENIX ATC 2014)
- FoundationDB Simulation Testing — [papers/foundationdb.md](../../../papers/foundationdb.md)
- Corbett et al., *Spanner: Google's Globally-Distributed Database* (OSDI 2012) — [papers/spanner.md](../../../papers/spanner.md)
- `etcd/raft` design documentation on separating deterministic state machines from storage and network I/O
