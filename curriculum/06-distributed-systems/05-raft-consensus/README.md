# Lesson 06-05: Consensus: Raft Leader Election & Log Replication

**Track:** `06-distributed-systems` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 120 min

**Paired Paper:** [*In Search of an Understandable Consensus Algorithm (Raft)*](../../../papers/raft.md) (Ongaro & Ousterhout, USENIX ATC 2014)

---

## 1. Why This Matters

Distributed metadata stores (`etcd`, `Consul`, CockroachDB ranges, Kafka KRaft) rely on **replicated state machines**: if every non-faulty replica applies the exact same sequence of commands in the exact same order, they stay identical even across crashes and network partitions.

Before Raft, Paxos was notorious for being easy to state in one decree and treacherous to engineer into a multi-step replicated log. Raft decomposes consensus into clean, testable invariants—and in this L4 lesson you will implement the **core Raft state machine** as a deterministic tick/message-passing module (the same pattern used by `etcd/raft` and FoundationDB-style simulation testing).

---

## 2. Core Mental Model

### Deterministic State Machine Design
Instead of spawning timers and network sockets inside the algorithm, each `Node` is a pure state machine driven by two inputs:
- `Tick()` — advances logical time by 1 tick (triggers elections or leader heartbeats).
- `Step(msg)` — processes one incoming `RequestVote` or `AppendEntries` RPC/response.

Outbound RPCs accumulate in an internal outbox retrieved via `DrainMessages()`.

```text
  election timeout             receives majority votes
  ┌──────────────┐            ┌───────────────────────┐
  ▼              │            ▼                       │
Follower ──► Candidate ──► Leader ──► Propose/Tick() ──► AppendEntries(prevIdx, prevTerm, entries, leaderCommit)
  ▲              │            │                              │
  └──────────────┴────────────┘                              ▼
       discovers higher term                  replicated to majority & Log[N].Term == CurrentTerm
                                                             │
                                                             ▼
                                                       CommitIndex = N
```

### Three Safety Pillars (Figure 2 & Figure 8)
1. **Election Safety & Term Fencing:**
   - Any message with `msg.Term > CurrentTerm` immediately demotes the node to `Follower`, updates `CurrentTerm = msg.Term`, and clears `VotedFor = -1` and `LeaderID = -1`.
   - Any message with `msg.Term < CurrentTerm` is rejected (or ignored for stale responses).
   - A voter grants at most **one** vote per term (`VotedFor == -1 || VotedFor == msg.From`) AND only if the candidate's log is **at least as up-to-date**:
     `msg.LastLogTerm > lastTerm || (msg.LastLogTerm == lastTerm && msg.LastLogIndex >= lastIndex)`.
2. **Log Matching & Safe Conflict Repair:**
   - `Log[0]` is a dummy sentinel `{Term: 0}` so Raft's 1-based indices map directly to `Log[i]`.
   - On `AppendEntries`, if `PrevLogIndex` is out of bounds or `Log[PrevLogIndex].Term != PrevLogTerm`, reply `Success: false`.
   - When `PrevLogIndex` matches, **only truncate** existing entries starting at index `idx` if an incoming entry at `idx` has a **conflicting term** (`Log[idx].Term != entry.Term`). Never truncate a matching longer log because a stale or shorter heartbeat arrived!
3. **The Figure 8 Commit Invariant:**
   - A leader **never** commits entries from a *previous* term merely by counting replicas!
   - It only advances `CommitIndex = N` when `N > CommitIndex`, `Log[N].Term == CurrentTerm`, and a strict majority ($\lfloor P/2 \rfloor + 1$) of peers have `matchIndex[p] >= N`. Earlier entries are committed indirectly by Log Matching.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 06-05
```

Open `work/06-05/raft.go` and implement `Node`:
1. `NewNode(id int, peers []int, electionTimeout int, heartbeatInterval int) *Node`
2. `LastLogIndex() int`, `LastLogTerm() int`, `ResetElectionTimeout(timeout int)`
3. `Tick()` — follower/candidate election start & leader heartbeat broadcast
4. `Step(msg Message)` — `MsgRequestVote`, `MsgRequestVoteResp`, `MsgAppendEntries`, `MsgAppendEntriesResp`
5. `Propose(cmd any) (index int, term int, isLeader bool)`
6. `DrainMessages() []Message` and `CommittedEntries() []LogEntry`

Run the automated test suite (covering elections, partitions, log conflict repair, and the Figure 8 safety test) and benchmark:
```bash
./learn test 06-05
./learn bench 06-05
```

---

## 4. Further Reading
- [Paper Distillation: Raft](../../../papers/raft.md)
- Diego Ongaro & John Ousterhout, [*In Search of an Understandable Consensus Algorithm*](https://raft.github.io/raft.pdf) (USENIX ATC 2014)
- `etcd/raft` design notes on separating deterministic state machines from I/O
