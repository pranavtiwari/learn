package raft

// Role represents a Raft node's current state.
type Role int

const (
	Follower Role = iota
	Candidate
	Leader
)

func (r Role) String() string {
	switch r {
	case Follower:
		return "Follower"
	case Candidate:
		return "Candidate"
	case Leader:
		return "Leader"
	default:
		return "Unknown"
	}
}

// LogEntry represents a single replicated state-machine entry.
type LogEntry struct {
	Term    int
	Command any
}

// MsgType identifies a Raft RPC or RPC response.
type MsgType int

const (
	MsgRequestVote MsgType = iota
	MsgRequestVoteResp
	MsgAppendEntries
	MsgAppendEntriesResp
)

// Message represents a deterministic Raft RPC or response passed between nodes.
type Message struct {
	Type MsgType
	From int
	To   int
	Term int

	// RequestVote fields
	LastLogIndex int
	LastLogTerm  int
	VoteGranted  bool

	// AppendEntries fields
	PrevLogIndex int
	PrevLogTerm  int
	Entries      []LogEntry
	LeaderCommit int
	Success      bool
	MatchIndex   int
}

// Node is a deterministic Raft consensus state machine (no timers or sockets).
type Node struct {
	ID          int
	Peers       []int
	Role        Role
	CurrentTerm int
	VotedFor    int
	LeaderID    int
	Log         []LogEntry // Log[0] is dummy sentinel {Term: 0}
	CommitIndex int

	electionTimeout   int
	heartbeatInterval int
	electionElapsed   int
	heartbeatElapsed  int

	votes      map[int]bool
	nextIndex  map[int]int
	matchIndex map[int]int
	outbox     []Message
}

// NewNode creates a Raft Follower with Log[0] = {Term: 0}, VotedFor = -1, LeaderID = -1.
// peers must contain all node IDs in the cluster (including id).
func NewNode(id int, peers []int, electionTimeout int, heartbeatInterval int) *Node {
	peersCopy := append([]int(nil), peers...)
	return &Node{
		ID:                id,
		Peers:             peersCopy,
		Role:              Follower,
		CurrentTerm:       0,
		VotedFor:          -1,
		LeaderID:          -1,
		Log:               []LogEntry{{Term: 0}},
		CommitIndex:       0,
		electionTimeout:   electionTimeout,
		heartbeatInterval: heartbeatInterval,
		votes:             make(map[int]bool),
		nextIndex:         make(map[int]int),
		matchIndex:        make(map[int]int),
	}
}

// LastLogIndex returns the 1-based index of the last log entry (0 when empty).
func (n *Node) LastLogIndex() int {
	return len(n.Log) - 1
}

// LastLogTerm returns the term of the last log entry (0 when empty).
func (n *Node) LastLogTerm() int {
	return n.Log[len(n.Log)-1].Term
}

// ResetElectionTimeout updates the node's election timeout and resets electionElapsed.
func (n *Node) ResetElectionTimeout(timeout int) {
	n.electionTimeout = timeout
	n.electionElapsed = 0
}

// Tick advances the node's logical clock by one tick.
func (n *Node) Tick() {
	switch n.Role {
	case Follower, Candidate:
		n.electionElapsed++
		if n.electionElapsed >= n.electionTimeout {
			n.startElection()
		}
	case Leader:
		n.heartbeatElapsed++
		if n.heartbeatElapsed >= n.heartbeatInterval {
			n.heartbeatElapsed = 0
			n.broadcastAppendEntries()
		}
	}
}

// Step processes a single incoming Raft message.
func (n *Node) Step(msg Message) {
	if msg.Term > n.CurrentTerm {
		n.becomeFollower(msg.Term)
	}

	switch msg.Type {
	case MsgRequestVote:
		n.handleRequestVote(msg)
	case MsgRequestVoteResp:
		n.handleRequestVoteResp(msg)
	case MsgAppendEntries:
		n.handleAppendEntries(msg)
	case MsgAppendEntriesResp:
		n.handleAppendEntriesResp(msg)
	}
}

// Propose submits a client command to the Raft log.
func (n *Node) Propose(cmd any) (index int, term int, isLeader bool) {
	if n.Role != Leader {
		return 0, 0, false
	}
	n.Log = append(n.Log, LogEntry{
		Term:    n.CurrentTerm,
		Command: cmd,
	})
	idx := n.LastLogIndex()
	n.matchIndex[n.ID] = idx
	n.nextIndex[n.ID] = idx + 1

	if len(n.Peers) == 1 {
		n.advanceCommitIndex()
		return idx, n.CurrentTerm, true
	}

	n.heartbeatElapsed = 0
	n.broadcastAppendEntries()
	return idx, n.CurrentTerm, true
}

// DrainMessages returns and clears all outbound messages queued since the last drain.
func (n *Node) DrainMessages() []Message {
	if len(n.outbox) == 0 {
		return nil
	}
	msgs := n.outbox
	n.outbox = nil
	return msgs
}

// CommittedEntries returns a copy of all committed log entries (Log[1 : CommitIndex+1]).
func (n *Node) CommittedEntries() []LogEntry {
	if n.CommitIndex <= 0 {
		return nil
	}
	out := make([]LogEntry, n.CommitIndex)
	copy(out, n.Log[1:n.CommitIndex+1])
	return out
}

func (n *Node) quorum() int {
	return len(n.Peers)/2 + 1
}

func (n *Node) becomeFollower(term int) {
	n.Role = Follower
	n.CurrentTerm = term
	n.VotedFor = -1
	n.LeaderID = -1
	n.votes = make(map[int]bool)
}

func (n *Node) startElection() {
	n.Role = Candidate
	n.CurrentTerm++
	n.VotedFor = n.ID
	n.LeaderID = -1
	n.electionElapsed = 0
	n.votes = map[int]bool{n.ID: true}

	if len(n.votes) >= n.quorum() {
		n.becomeLeader()
		return
	}

	lastIdx := n.LastLogIndex()
	lastTerm := n.LastLogTerm()
	for _, peer := range n.Peers {
		if peer == n.ID {
			continue
		}
		n.enqueue(Message{
			Type:         MsgRequestVote,
			From:         n.ID,
			To:           peer,
			Term:         n.CurrentTerm,
			LastLogIndex: lastIdx,
			LastLogTerm:  lastTerm,
		})
	}
}

func (n *Node) becomeLeader() {
	n.Role = Leader
	n.LeaderID = n.ID
	n.heartbeatElapsed = 0
	n.nextIndex = make(map[int]int, len(n.Peers))
	n.matchIndex = make(map[int]int, len(n.Peers))
	nextIdx := n.LastLogIndex() + 1
	for _, peer := range n.Peers {
		n.nextIndex[peer] = nextIdx
		n.matchIndex[peer] = 0
	}
	n.matchIndex[n.ID] = n.LastLogIndex()
	n.broadcastAppendEntries()
}

func (n *Node) isLogUpToDate(candLastIdx, candLastTerm int) bool {
	myLastTerm := n.LastLogTerm()
	if candLastTerm != myLastTerm {
		return candLastTerm > myLastTerm
	}
	return candLastIdx >= n.LastLogIndex()
}

func (n *Node) handleRequestVote(msg Message) {
	if msg.Term < n.CurrentTerm {
		n.enqueue(Message{
			Type:        MsgRequestVoteResp,
			From:        n.ID,
			To:          msg.From,
			Term:        n.CurrentTerm,
			VoteGranted: false,
		})
		return
	}

	canVote := n.VotedFor == -1 || n.VotedFor == msg.From
	granted := false
	if canVote && n.isLogUpToDate(msg.LastLogIndex, msg.LastLogTerm) {
		granted = true
		n.VotedFor = msg.From
		n.electionElapsed = 0
	}

	n.enqueue(Message{
		Type:        MsgRequestVoteResp,
		From:        n.ID,
		To:          msg.From,
		Term:        n.CurrentTerm,
		VoteGranted: granted,
	})
}

func (n *Node) handleRequestVoteResp(msg Message) {
	if n.Role != Candidate || msg.Term != n.CurrentTerm {
		return
	}
	if !msg.VoteGranted {
		return
	}
	n.votes[msg.From] = true
	if len(n.votes) >= n.quorum() {
		n.becomeLeader()
	}
}

func (n *Node) broadcastAppendEntries() {
	for _, peer := range n.Peers {
		if peer == n.ID {
			continue
		}
		n.sendAppendEntries(peer)
	}
}

func (n *Node) sendAppendEntries(peer int) {
	nextIdx := n.nextIndex[peer]
	if nextIdx < 1 {
		nextIdx = 1
	}
	if nextIdx > len(n.Log) {
		nextIdx = len(n.Log)
	}
	prevIdx := nextIdx - 1
	prevTerm := n.Log[prevIdx].Term

	var entries []LogEntry
	if nextIdx < len(n.Log) {
		entries = make([]LogEntry, len(n.Log)-nextIdx)
		copy(entries, n.Log[nextIdx:])
	}

	n.enqueue(Message{
		Type:         MsgAppendEntries,
		From:         n.ID,
		To:           peer,
		Term:         n.CurrentTerm,
		PrevLogIndex: prevIdx,
		PrevLogTerm:  prevTerm,
		Entries:      entries,
		LeaderCommit: n.CommitIndex,
	})
}

func (n *Node) handleAppendEntries(msg Message) {
	if msg.Term < n.CurrentTerm {
		n.enqueue(Message{
			Type:    MsgAppendEntriesResp,
			From:    n.ID,
			To:      msg.From,
			Term:    n.CurrentTerm,
			Success: false,
		})
		return
	}

	n.Role = Follower
	n.LeaderID = msg.From
	n.electionElapsed = 0

	if msg.PrevLogIndex < 0 || msg.PrevLogIndex >= len(n.Log) || n.Log[msg.PrevLogIndex].Term != msg.PrevLogTerm {
		hintIdx := msg.PrevLogIndex
		if hintIdx > n.LastLogIndex() {
			hintIdx = n.LastLogIndex()
		}
		n.enqueue(Message{
			Type:       MsgAppendEntriesResp,
			From:       n.ID,
			To:         msg.From,
			Term:       n.CurrentTerm,
			Success:    false,
			MatchIndex: hintIdx,
		})
		return
	}

	// Merge incoming entries without truncating already-matching longer logs.
	for i, entry := range msg.Entries {
		idx := msg.PrevLogIndex + 1 + i
		if idx < len(n.Log) {
			if n.Log[idx].Term != entry.Term {
				n.Log = append(n.Log[:idx], msg.Entries[i:]...)
				break
			}
		} else {
			n.Log = append(n.Log, msg.Entries[i:]...)
			break
		}
	}

	lastNewIdx := msg.PrevLogIndex + len(msg.Entries)
	if msg.LeaderCommit > n.CommitIndex {
		commit := msg.LeaderCommit
		if lastNewIdx < commit {
			commit = lastNewIdx
		}
		if n.LastLogIndex() < commit {
			commit = n.LastLogIndex()
		}
		if commit > n.CommitIndex {
			n.CommitIndex = commit
		}
	}

	n.enqueue(Message{
		Type:       MsgAppendEntriesResp,
		From:       n.ID,
		To:         msg.From,
		Term:       n.CurrentTerm,
		Success:    true,
		MatchIndex: lastNewIdx,
	})
}

func (n *Node) handleAppendEntriesResp(msg Message) {
	if n.Role != Leader || msg.Term != n.CurrentTerm {
		return
	}

	if !msg.Success {
		next := n.nextIndex[msg.From] - 1
		if msg.MatchIndex > 0 && msg.MatchIndex+1 < next {
			next = msg.MatchIndex + 1
		}
		if next < 1 {
			next = 1
		}
		n.nextIndex[msg.From] = next
		n.sendAppendEntries(msg.From)
		return
	}

	if msg.MatchIndex > n.matchIndex[msg.From] {
		n.matchIndex[msg.From] = msg.MatchIndex
	}
	if msg.MatchIndex+1 > n.nextIndex[msg.From] {
		n.nextIndex[msg.From] = msg.MatchIndex + 1
	}

	n.advanceCommitIndex()
}

func (n *Node) advanceCommitIndex() {
	n.matchIndex[n.ID] = n.LastLogIndex()
	// Figure 8 rule: only commit entries from the leader's current term by counting replicas.
	for idx := n.LastLogIndex(); idx > n.CommitIndex; idx-- {
		if n.Log[idx].Term != n.CurrentTerm {
			continue
		}
		replicated := 0
		for _, peer := range n.Peers {
			if n.matchIndex[peer] >= idx {
				replicated++
			}
		}
		if replicated >= n.quorum() {
			n.CommitIndex = idx
			break
		}
	}
}

func (n *Node) enqueue(msg Message) {
	if len(msg.Entries) > 0 {
		cp := make([]LogEntry, len(msg.Entries))
		copy(cp, msg.Entries)
		msg.Entries = cp
	}
	n.outbox = append(n.outbox, msg)
}
