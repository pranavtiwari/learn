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
// Followers/Candidates start an election when electionElapsed >= electionTimeout.
// Leaders broadcast AppendEntries heartbeats when heartbeatElapsed >= heartbeatInterval.
func (n *Node) Tick() {
	// TODO: implement
}

// Step processes a single incoming Raft message.
func (n *Node) Step(msg Message) {
	// TODO: implement
}

// Propose submits a client command to the Raft log.
// Returns (index, term, true) if this node is the Leader, or (0, 0, false) otherwise.
func (n *Node) Propose(cmd any) (index int, term int, isLeader bool) {
	// TODO: implement
	return 0, 0, false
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
