# Hints for 06-05: Raft Leader Election & Log Replication

## Level 1 — Sentinel Entry and Term Handling
Initialize `Log: []LogEntry{{Term: 0}}`, `VotedFor: -1`, `LeaderID: -1`. That makes `LastLogIndex() == len(n.Log) - 1` and `LastLogTerm() == n.Log[len(n.Log)-1].Term` work cleanly even when no commands have been proposed yet.

At the top of `Step(msg)`:
- If `msg.Term > n.CurrentTerm`: call `becomeFollower(msg.Term)` (`Role = Follower`, `CurrentTerm = msg.Term`, `VotedFor = -1`, `LeaderID = -1`, `votes = nil`), then fall through to handle the message in the new term!
- Remember single-node clusters (`len(n.Peers) == 1`): when starting an election, voting for yourself immediately reaches quorum `1/2 + 1 = 1`, so become `Leader` right away.

## Level 2 — `AppendEntries` Log Conflict Handling & Outbox Safety
Inside `handleAppendEntries(msg)`:
1. Check `msg.PrevLogIndex < len(n.Log)` and `n.Log[msg.PrevLogIndex].Term == msg.PrevLogTerm`. If not, reply `Success: false` (and set `MatchIndex: min(msg.PrevLogIndex, n.LastLogIndex())`).
2. Iterate `i, entry := range msg.Entries` with `idx := msg.PrevLogIndex + 1 + i`:
   - If `idx < len(n.Log)`: if `n.Log[idx].Term != entry.Term`, truncate `n.Log = n.Log[:idx]` and append remaining `msg.Entries[i:]`, then break.
   - Else (`idx == len(n.Log)`): append `msg.Entries[i:]` and break.
3. Update `CommitIndex = min(msg.LeaderCommit, n.LastLogIndex())` if `msg.LeaderCommit > n.CommitIndex`.
4. Always copy `Entries` slices when enqueueing or draining `Message`s so a caller or later truncation cannot mutate an in-flight message!

## Level 3 — Leader Commit Advancement (Figure 8) & Retries
On `MsgAppendEntriesResp`:
- If `n.Role != Leader || msg.Term != n.CurrentTerm`, ignore it.
- If `!msg.Success`: decrement `n.nextIndex[msg.From]` (minimum `1`; you can also clamp using `msg.MatchIndex+1` if lower) and immediately send a retry `MsgAppendEntries` to `msg.From` with `PrevLogIndex = nextIdx - 1`.
- If `msg.Success`: update `matchIndex[msg.From] = max(matchIndex[msg.From], msg.MatchIndex)` and `nextIndex[msg.From] = max(nextIndex[msg.From], msg.MatchIndex+1)`. Then scan `N` from `n.LastLogIndex()` down to `n.CommitIndex + 1`:
  - Only consider `N` if `n.Log[N].Term == n.CurrentTerm`!
  - Count how many peers have `matchIndex[p] >= N` (using `matchIndex[n.ID] = n.LastLogIndex()`). If `count >= len(n.Peers)/2 + 1`, set `n.CommitIndex = N` and break.
