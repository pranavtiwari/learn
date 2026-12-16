package raft

import (
	"fmt"
	"reflect"
	"testing"
)

// cluster is a deterministic in-memory simulation harness for Raft nodes.
type cluster struct {
	nodes       map[int]*Node
	ids         []int
	blocked     map[[2]int]bool
	leaderTerms map[int]map[int]bool // term -> set of leader IDs observed
}

func newCluster(size int, heartbeat int) *cluster {
	ids := make([]int, size)
	for i := 0; i < size; i++ {
		ids[i] = i + 1
	}
	nodes := make(map[int]*Node, size)
	for i, id := range ids {
		// Staggered election timeouts prevent split-vote livelock deterministically.
		timeout := 10 + i*5
		nodes[id] = NewNode(id, ids, timeout, heartbeat)
	}
	return &cluster{
		nodes:       nodes,
		ids:         ids,
		blocked:     make(map[[2]int]bool),
		leaderTerms: make(map[int]map[int]bool),
	}
}

func (c *cluster) disconnect(a, b int) {
	c.blocked[[2]int{a, b}] = true
	c.blocked[[2]int{b, a}] = true
}

func (c *cluster) isolate(id int) {
	for _, peer := range c.ids {
		if peer != id {
			c.disconnect(id, peer)
		}
	}
}

func (c *cluster) partition(groupA, groupB []int) {
	c.heal()
	for _, a := range groupA {
		for _, b := range groupB {
			c.disconnect(a, b)
		}
	}
}

func (c *cluster) heal() {
	c.blocked = make(map[[2]int]bool)
}

func (c *cluster) stepAll() {
	for round := 0; round < 32; round++ {
		var queue []Message
		for _, id := range c.ids {
			queue = append(queue, c.nodes[id].DrainMessages()...)
		}
		if len(queue) == 0 {
			return
		}
		for _, msg := range queue {
			if c.blocked[[2]int{msg.From, msg.To}] {
				continue
			}
			c.nodes[msg.To].Step(msg)
		}
		c.checkElectionSafety()
	}
}

func (c *cluster) tick(n int) {
	for i := 0; i < n; i++ {
		for _, id := range c.ids {
			c.nodes[id].Tick()
		}
		c.stepAll()
		c.checkElectionSafety()
	}
}

func (c *cluster) checkElectionSafety() {
	for _, id := range c.ids {
		node := c.nodes[id]
		if node.Role == Leader {
			if c.leaderTerms[node.CurrentTerm] == nil {
				c.leaderTerms[node.CurrentTerm] = make(map[int]bool)
			}
			c.leaderTerms[node.CurrentTerm][node.ID] = true
			if len(c.leaderTerms[node.CurrentTerm]) > 1 {
				panic(fmt.Sprintf("election safety violated in term %d: leaders=%v", node.CurrentTerm, c.leaderTerms[node.CurrentTerm]))
			}
		}
	}
}

func (c *cluster) leaderIn(subset []int) *Node {
	var leaders []*Node
	for _, id := range subset {
		if c.nodes[id].Role == Leader {
			leaders = append(leaders, c.nodes[id])
		}
	}
	if len(leaders) == 0 {
		return nil
	}
	best := leaders[0]
	for _, l := range leaders[1:] {
		if l.CurrentTerm > best.CurrentTerm {
			best = l
		}
	}
	return best
}

func (c *cluster) mustElectLeader(t *testing.T, subset []int, maxTicks int) *Node {
	t.Helper()
	for i := 0; i < maxTicks; i++ {
		c.tick(1)
		if l := c.leaderIn(subset); l != nil {
			return l
		}
	}
	t.Fatalf("failed to elect leader in subset %v within %d ticks", subset, maxTicks)
	return nil
}

func TestInitialLeaderElection(t *testing.T) {
	for _, size := range []int{1, 3, 5} {
		cl := newCluster(size, 3)
		leader := cl.mustElectLeader(t, cl.ids, 40)
		if leader.CurrentTerm < 1 {
			t.Fatalf("expected leader term >= 1, got %d", leader.CurrentTerm)
		}

		// Followers should stabilize without starting spurious elections
		termBefore := leader.CurrentTerm
		cl.tick(30)
		if leader.Role != Leader || leader.CurrentTerm != termBefore {
			t.Fatalf("leader lost leadership unexpectedly during steady heartbeats")
		}
	}
}

func TestBasicLogReplicationAndCommit(t *testing.T) {
	cl := newCluster(3, 2)
	leader := cl.mustElectLeader(t, cl.ids, 40)

	commands := []string{"set x=1", "set y=2", "set z=3"}
	for _, cmd := range commands {
		idx, term, ok := leader.Propose(cmd)
		if !ok || idx == 0 || term != leader.CurrentTerm {
			t.Fatalf("Propose(%q) failed: (%d, %d, %v)", cmd, idx, term, ok)
		}
		cl.stepAll()
	}
	// Extra heartbeat ticks deliver updated LeaderCommit to followers
	cl.tick(4)

	for _, id := range cl.ids {
		committed := cl.nodes[id].CommittedEntries()
		if len(committed) != len(commands) {
			t.Fatalf("node %d committed %d entries, want %d", id, len(committed), len(commands))
		}
		for i, cmd := range commands {
			if committed[i].Command != cmd {
				t.Fatalf("node %d entry %d = %v, want %v", id, i+1, committed[i].Command, cmd)
			}
		}
	}

	// Non-leader must reject proposals
	for _, id := range cl.ids {
		if id == leader.ID {
			continue
		}
		if _, _, ok := cl.nodes[id].Propose("bad"); ok {
			t.Fatalf("follower %d accepted proposal", id)
		}
	}
}

func TestElectionRestrictionUpToDateLog(t *testing.T) {
	voter := NewNode(1, []int{1, 2, 3}, 10, 2)
	voter.Log = []LogEntry{
		{Term: 0},
		{Term: 2, Command: "a"},
		{Term: 2, Command: "b"},
	}
	voter.CurrentTerm = 2

	// Candidate with older last term (1) but longer log (3 entries) must be REJECTED
	voter.Step(Message{
		Type:         MsgRequestVote,
		From:         2,
		To:           1,
		Term:         3,
		LastLogIndex: 3,
		LastLogTerm:  1,
	})
	resps := voter.DrainMessages()
	if len(resps) != 1 || resps[0].VoteGranted {
		t.Fatalf("expected vote denial for candidate with lower LastLogTerm, got %+v", resps)
	}

	// Candidate with same term (2) but shorter log (1 entry) must be REJECTED
	voter.Step(Message{
		Type:         MsgRequestVote,
		From:         3,
		To:           1,
		Term:         3,
		LastLogIndex: 1,
		LastLogTerm:  2,
	})
	resps = voter.DrainMessages()
	if len(resps) != 1 || resps[0].VoteGranted {
		t.Fatalf("expected vote denial for candidate with shorter log in same term, got %+v", resps)
	}

	// Candidate with same term (2) and equal length (2 entries) must be GRANTED (VotedFor is still -1)
	voter.Step(Message{
		Type:         MsgRequestVote,
		From:         3,
		To:           1,
		Term:         4,
		LastLogIndex: 2,
		LastLogTerm:  2,
	})
	resps = voter.DrainMessages()
	if len(resps) != 1 || !resps[0].VoteGranted {
		t.Fatalf("expected vote grant for up-to-date candidate, got %+v", resps)
	}
}

func TestNetworkPartitionAndHeal(t *testing.T) {
	cl := newCluster(5, 2)
	oldLeader := cl.mustElectLeader(t, cl.ids, 50)
	oldLeader.Propose("before-partition")
	cl.tick(4)

	// Put oldLeader + 1 follower in minority; 3 nodes in majority
	minority := []int{oldLeader.ID}
	var majority []int
	for _, id := range cl.ids {
		if id == oldLeader.ID {
			continue
		}
		if len(minority) < 2 {
			minority = append(minority, id)
		} else {
			majority = append(majority, id)
		}
	}
	cl.partition(minority, majority)

	// Minority cannot commit new proposals
	uncommittedIdx, _, ok := oldLeader.Propose("minority-uncommitted")
	if !ok {
		t.Fatal("oldLeader should still believe it is leader until partitioned election")
	}
	cl.tick(4)
	if oldLeader.CommitIndex >= uncommittedIdx {
		t.Fatalf("minority leader committed entry %d without quorum!", uncommittedIdx)
	}

	// Majority elects a new leader and commits new entries
	newLeader := cl.mustElectLeader(t, majority, 60)
	if newLeader.ID == oldLeader.ID {
		t.Fatal("new leader must be in majority partition")
	}
	newLeader.Propose("majority-cmd-1")
	newLeader.Propose("majority-cmd-2")
	cl.tick(6)

	// Heal network: oldLeader must step down, overwrite its uncommitted minority entry, and match majority
	cl.heal()
	cl.tick(10)

	if oldLeader.Role != Follower {
		t.Fatalf("old leader did not step down after partition healed; role=%v", oldLeader.Role)
	}

	want := newLeader.CommittedEntries()
	if len(want) != 3 {
		t.Fatalf("expected 3 committed entries, got %d (%+v)", len(want), want)
	}
	for _, id := range cl.ids {
		got := cl.nodes[id].CommittedEntries()
		if !reflect.DeepEqual(got, want) {
			t.Fatalf("node %d diverged after heal:\n got: %+v\nwant: %+v", id, got, want)
		}
	}
}

func TestLogConflictOverwritingAndNoStaleTruncation(t *testing.T) {
	follower := NewNode(2, []int{1, 2, 3}, 10, 2)
	follower.CurrentTerm = 4
	follower.Log = []LogEntry{
		{Term: 0},
		{Term: 1, Command: "c1"},
		{Term: 1, Command: "c2"},
		{Term: 2, Command: "stale-3"},
		{Term: 2, Command: "stale-4"},
	}

	// Leader in term 5 sends entry at index 3 with Term 4 -> conflicts with stale Term 2
	follower.Step(Message{
		Type:         MsgAppendEntries,
		From:         1,
		To:           2,
		Term:         5,
		PrevLogIndex: 2,
		PrevLogTerm:  1,
		Entries: []LogEntry{
			{Term: 4, Command: "real-3"},
			{Term: 5, Command: "real-4"},
			{Term: 5, Command: "real-5"},
		},
		LeaderCommit: 4,
	})
	resps := follower.DrainMessages()
	if len(resps) != 1 || !resps[0].Success {
		t.Fatalf("expected conflict repair AppendEntries to succeed, got %+v", resps)
	}
	if follower.LastLogIndex() != 5 || follower.Log[3].Command != "real-3" || follower.CommitIndex != 4 {
		t.Fatalf("unexpected log state after conflict repair: %+v, commit=%d", follower.Log, follower.CommitIndex)
	}

	// Out-of-order/stale shorter AppendEntries carrying matching prefix up to index 3 MUST NOT truncate index 4..5
	follower.Step(Message{
		Type:         MsgAppendEntries,
		From:         1,
		To:           2,
		Term:         5,
		PrevLogIndex: 2,
		PrevLogTerm:  1,
		Entries:      []LogEntry{{Term: 4, Command: "real-3"}},
		LeaderCommit: 3,
	})
	if follower.LastLogIndex() != 5 || follower.CommitIndex != 4 {
		t.Fatalf("stale shorter AppendEntries truncated valid suffix or regressed CommitIndex: len=%d commit=%d",
			follower.LastLogIndex(), follower.CommitIndex)
	}
}

func TestFigure8CurrentTermCommitRule(t *testing.T) {
	// Directly test Ongaro & Ousterhout Figure 8 safety invariant:
	// Leader in term 4 replicates an entry at index 2 from old term 2 to a majority (nodes 1, 2, 3 of 5).
	// It MUST NOT commit index 2 until an entry from its current term 4 is replicated to a majority.
	peers := []int{1, 2, 3, 4, 5}
	leader := NewNode(1, peers, 10, 2)
	leader.CurrentTerm = 3
	leader.Log = []LogEntry{
		{Term: 0},
		{Term: 1, Command: "init"},
		{Term: 2, Command: "old-term-entry"},
	}
	// Elect node 1 as Leader in term 4 purely via Tick() + Step().
	for i := 0; i < 10; i++ {
		leader.Tick()
	}
	leader.DrainMessages()
	leader.Step(Message{Type: MsgRequestVoteResp, From: 2, To: 1, Term: 4, VoteGranted: true})
	leader.Step(Message{Type: MsgRequestVoteResp, From: 3, To: 1, Term: 4, VoteGranted: true})
	if leader.Role != Leader || leader.CurrentTerm != 4 {
		t.Fatalf("expected node 1 to become Leader in term 4, got role=%v term=%d", leader.Role, leader.CurrentTerm)
	}
	leader.DrainMessages()

	// Majority (1, 2, 3) now has index 2 (from term 2), while leader is in term 4
	leader.Step(Message{Type: MsgAppendEntriesResp, From: 2, To: 1, Term: 4, Success: true, MatchIndex: 2})
	leader.Step(Message{Type: MsgAppendEntriesResp, From: 3, To: 1, Term: 4, Success: true, MatchIndex: 2})

	if leader.CommitIndex != 0 {
		t.Fatalf("Figure 8 VIOLATION: leader in term 4 committed old-term (term 2) entry purely by replica count! CommitIndex=%d", leader.CommitIndex)
	}

	// Now propose a current-term (term 4) entry at index 3 and replicate to majority
	idx, _, ok := leader.Propose("current-term-entry")
	if !ok || idx != 3 {
		t.Fatalf("expected proposal at index 3, got %d (%v)", idx, ok)
	}
	leader.DrainMessages()

	leader.Step(Message{Type: MsgAppendEntriesResp, From: 2, To: 1, Term: 4, Success: true, MatchIndex: 3})
	leader.Step(Message{Type: MsgAppendEntriesResp, From: 3, To: 1, Term: 4, Success: true, MatchIndex: 3})

	// Once index 3 (term 4) is committed, index 2 (term 2) is indirectly committed as well!
	if leader.CommitIndex != 3 {
		t.Fatalf("expected CommitIndex to advance to 3 once current-term entry reached majority, got %d", leader.CommitIndex)
	}
}

func TestRepeatedLeaderFailoverSafety(t *testing.T) {
	cl := newCluster(5, 2)
	expectedCmds := []string{"k1=v1", "k2=v2", "k3=v3"}

	for round, cmd := range expectedCmds {
		leader := cl.mustElectLeader(t, cl.ids, 60)
		leader.Propose(cmd)
		cl.tick(6)

		if round < len(expectedCmds)-1 {
			// Isolate current leader and force remaining 4 nodes to elect a new leader
			cl.isolate(leader.ID)
			var survivors []int
			for _, id := range cl.ids {
				if id != leader.ID {
					survivors = append(survivors, id)
				}
			}
			nextLeader := cl.mustElectLeader(t, survivors, 60)
			if nextLeader.ID == leader.ID {
				t.Fatalf("isolated leader remained active")
			}
		}
	}

	cl.heal()
	cl.tick(12)

	base := cl.nodes[1].CommittedEntries()
	if len(base) != len(expectedCmds) {
		t.Fatalf("expected %d committed entries, got %d", len(expectedCmds), len(base))
	}
	for _, id := range cl.ids {
		got := cl.nodes[id].CommittedEntries()
		if !reflect.DeepEqual(got, base) {
			t.Fatalf("node %d committed entries differ from node 1:\ngot:  %+v\nwant: %+v", id, got, base)
		}
	}
}

func TestAppendEntriesCommitClampedToLastNewEntry(t *testing.T) {
	n := NewNode(2, []int{1, 2, 3}, 10, 2)
	n.CurrentTerm = 1
	n.Log = []LogEntry{
		{Term: 0},
		{Term: 1, Command: "committed"},
		{Term: 1, Command: "stale-uncommitted-2"},
		{Term: 1, Command: "stale-uncommitted-3"},
	}

	// Heartbeat (Entries empty) at PrevLogIndex=1 with LeaderCommit=3 must
	// clamp CommitIndex to lastNewIdx=1, not Follower's stale LastLogIndex=3.
	n.Step(Message{
		Type:         MsgAppendEntries,
		From:         1,
		To:           2,
		Term:         2,
		PrevLogIndex: 1,
		PrevLogTerm:  1,
		Entries:      nil,
		LeaderCommit: 3,
	})
	if n.CommitIndex != 1 {
		t.Fatalf("CommitIndex = %d, want 1 (clamped to lastNewIdx=1)", n.CommitIndex)
	}
}

func BenchmarkRaftReplication(b *testing.B) {
	cl := newCluster(3, 2)
	var leader *Node
	for i := 0; i < 40; i++ {
		cl.tick(1)
		if l := cl.leaderIn(cl.ids); l != nil {
			leader = l
			break
		}
	}
	if leader == nil {
		b.Fatal("failed to elect leader for benchmark")
	}

	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		leader.Propose(i)
		cl.stepAll()
	}
}
