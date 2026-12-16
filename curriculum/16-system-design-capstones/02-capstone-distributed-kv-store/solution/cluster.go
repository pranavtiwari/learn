package distkv

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"sync"
)

// Cluster is a multi-shard Raft-replicated KV store simulated in-process:
// keys route via the ring, each shard replicates through a quorum of
// nodes before committing, and every node persists via its own WAL.
type Cluster struct {
	dir      string
	shards   []*shardGroup
	ring     *HashRing
	replicas int
	byID     map[string]*node
	nodeShard map[string]int
}

type shardGroup struct {
	mu     sync.Mutex
	id     int
	nodes  []*node
	leader int // index into nodes, -1 = none
}

type node struct {
	id            string
	dir           string
	store         *KVStore
	wal           *WAL
	log           []LogEntry
	commitIndex   uint64
	term          uint64
	alive         bool
	partitioned   bool
	snapshotIndex uint64
	snapshotTerm  uint64
}

func (g *shardGroup) quorum() int { return len(g.nodes)/2 + 1 }

func (n *node) lastIndex() uint64 {
	if len(n.log) > 0 {
		return n.log[len(n.log)-1].Index
	}
	return n.snapshotIndex
}

func (n *node) lastTerm() uint64 {
	if len(n.log) > 0 {
		return n.log[len(n.log)-1].Term
	}
	return n.snapshotTerm
}

func (n *node) entryByIndex(idx uint64) *LogEntry {
	if len(n.log) == 0 {
		return nil
	}
	pos := idx - n.log[0].Index
	if idx < n.log[0].Index || pos >= uint64(len(n.log)) {
		return nil
	}
	e := n.log[pos]
	return &e
}

func (n *node) appendLocal(e LogEntry) error {
	if n.wal != nil {
		if err := n.wal.Append(e); err != nil {
			return err
		}
	}
	n.log = append(n.log, e)
	return nil
}

func (n *node) applyUpToCommit() {
	for _, e := range n.log {
		if e.Index > n.store.LastApplied() && e.Index <= n.commitIndex {
			n.store.Apply(e)
		}
	}
}

func (n *node) rewriteWAL(entries []LogEntry) error {
	if n.wal == nil {
		return ErrUnavailable
	}
	return n.wal.rewrite(entries)
}

func (n *node) truncateBeyond(idx uint64) {
	cut := len(n.log)
	for i, e := range n.log {
		if e.Index > idx {
			cut = i
			break
		}
	}
	kept := append([]LogEntry(nil), n.log[:cut]...)
	n.log = kept
	_ = n.rewriteWAL(kept)
}

func sameEntry(a, b LogEntry) bool {
	return a.Index == b.Index && a.Term == b.Term && a.Op == b.Op &&
		a.Key == b.Key && a.Value == b.Value && a.ClientID == b.ClientID && a.Seq == b.Seq
}

// syncFromLeader brings n's log up to leader's entries with Index <= upTo:
// it truncates at the first divergent entry (or beyond upTo), adopting
// leader's snapshot when the needed prefix is only in its snapshot,
// then adopts leader's commit index (capped at its own log).
func (n *node) syncFromLeader(leader *node, upTo uint64) {
	// Find first divergence from the leader within the shared log span (after snapshots).
	limit := upTo
	startIdx := n.snapshotIndex + 1
	if leader.snapshotIndex+1 > startIdx {
		startIdx = leader.snapshotIndex + 1
	}
	for idx := startIdx; idx <= limit; idx++ {
		mine := n.entryByIndex(idx)
		theirs := leader.entryByIndex(idx)
		if mine == nil || theirs == nil {
			break
		}
		if !sameEntry(*mine, *theirs) {
			n.truncateBeyond(idx - 1)
			break
		}
	}
	if n.lastIndex() > upTo {
		n.truncateBeyond(upTo)
	}
	for {
		next := n.lastIndex() + 1
		if next <= n.snapshotIndex {
			next = n.snapshotIndex + 1
		}
		if next > upTo {
			break
		}
		e := leader.entryByIndex(next)
		if e == nil {
			if next <= leader.snapshotIndex {
				if err := n.loadSnapshotFromDir(leader.dir); err != nil {
					break
				}
				continue
			}
			break // leader's own snapshot-covered prefix not adoptable; stop
		}
		if err := n.appendLocal(*e); err != nil {
			break
		}
	}
	if leader.commitIndex > n.commitIndex {
		n.commitIndex = leader.commitIndex
		if n.commitIndex > n.lastIndex() {
			n.commitIndex = n.lastIndex()
		}
	}
	n.applyUpToCommit()
}

func (n *node) snapshotPath() string { return filepath.Join(n.dir, "snapshot.json") }

type snapshotFile struct {
	Snapshot Snapshot
	Term     uint64
}

func (n *node) loadSnapshotFromDir(dir string) error {
	data, err := os.ReadFile(filepath.Join(dir, "snapshot.json"))
	if err != nil {
		return err
	}
	var sf snapshotFile
	if err := json.Unmarshal(data, &sf); err != nil {
		return err
	}
	n.store.Restore(sf.Snapshot)
	n.snapshotIndex = sf.Snapshot.LastIndex
	n.snapshotTerm = sf.Term
	kept := make([]LogEntry, 0, len(n.log))
	for _, e := range n.log {
		if e.Index > n.snapshotIndex {
			kept = append(kept, e)
		}
	}
	if len(kept) != len(n.log) {
		n.log = kept
		if n.wal != nil {
			_ = n.rewriteWAL(kept)
		}
	}
	if n.commitIndex < n.snapshotIndex {
		n.commitIndex = n.snapshotIndex
	}
	return nil
}

func nodeID(shard, replica int) string {
	return fmt.Sprintf("shard-%d-node-%d", shard, replica)
}

// NewCluster creates/reopens a cluster under dir with numShards shard
// groups of `replicas` nodes each (replicas must be odd, >= 1).
// Node 0 of each shard starts as leader, term 1, replaying any
// existing WAL/snapshot state found under dir.
func NewCluster(dir string, numShards, replicas int) (*Cluster, error) {
	if dir == "" || numShards < 1 || replicas < 1 || replicas%2 == 0 {
		return nil, fmt.Errorf("%w: need dir, numShards>=1, odd replicas>=1", ErrInvalidInput)
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return nil, err
	}
	c := &Cluster{
		dir:       dir,
		ring:      NewHashRing(64),
		replicas:  replicas,
		byID:      map[string]*node{},
		nodeShard: map[string]int{},
	}
	for s := 0; s < numShards; s++ {
		g := &shardGroup{id: s, leader: 0}
		if err := c.ring.AddNode(fmt.Sprintf("shard-%d", s)); err != nil {
			return nil, err
		}
		for r := 0; r < replicas; r++ {
			id := nodeID(s, r)
			ndir := filepath.Join(dir, id)
			if err := os.MkdirAll(ndir, 0o755); err != nil {
				return nil, err
			}
			nd := &node{id: id, dir: ndir, store: NewKVStore(), alive: true, term: 1}
			_ = nd.loadSnapshotFromDir(ndir) // absent on first creation
			wal, entries, err := OpenWAL(filepath.Join(ndir, "wal.log"))
			if err != nil {
				return nil, err
			}
			nd.wal = wal
			nd.log = entries
			nd.commitIndex = nd.snapshotIndex
			nd.applyUpToCommit()
			g.nodes = append(g.nodes, nd)
			c.byID[id] = nd
			c.nodeShard[id] = s
		}
		// Elect initial leader for shard: highest (lastTerm, lastIndex), tie-breaking lowest index.
		bestLeader := 0
		bestTerm, bestIdx := g.nodes[0].lastTerm(), g.nodes[0].lastIndex()
		for r := 1; r < len(g.nodes); r++ {
			t, idx := g.nodes[r].lastTerm(), g.nodes[r].lastIndex()
			if t > bestTerm || (t == bestTerm && idx > bestIdx) {
				bestLeader, bestTerm, bestIdx = r, t, idx
			}
		}
		g.leader = bestLeader
		leader := g.nodes[g.leader]
		if leader.term < leader.lastTerm() {
			leader.term = leader.lastTerm()
		}
		// Replay committed post-snapshot WAL entries present on a quorum with matching term.
		quorumCommit := leader.snapshotIndex
		for idx := leader.snapshotIndex + 1; idx <= leader.lastIndex(); idx++ {
			le := leader.entryByIndex(idx)
			if le == nil {
				break
			}
			count := 0
			for _, nd := range g.nodes {
				if nd.snapshotIndex >= idx {
					if nd.snapshotIndex > idx || nd.snapshotTerm == le.Term {
						count++
					}
				} else if ne := nd.entryByIndex(idx); ne != nil && ne.Term == le.Term {
					count++
				}
			}
			if count >= g.quorum() {
				quorumCommit = idx
			} else {
				break
			}
		}
		for _, nd := range g.nodes {
			if nd.term < nd.lastTerm() {
				nd.term = nd.lastTerm()
			}
			if quorumCommit > nd.commitIndex {
				commit := quorumCommit
				if nd.lastIndex() < commit {
					commit = nd.lastIndex()
				}
				for check := nd.commitIndex + 1; check <= commit; check++ {
					ne := nd.entryByIndex(check)
					le := leader.entryByIndex(check)
					if ne == nil || le == nil || ne.Term != le.Term {
						commit = check - 1
						break
					}
				}
				if commit > nd.commitIndex {
					nd.commitIndex = commit
					nd.applyUpToCommit()
				}
			}
		}
		c.shards = append(c.shards, g)
	}
	return c, nil
}

func (c *Cluster) ShardForKey(key string) int {
	owner, ok := c.ring.Owner(key)
	if !ok {
		return 0
	}
	var idx int
	if _, err := fmt.Sscanf(owner, "shard-%d", &idx); err != nil || idx < 0 || idx >= len(c.shards) {
		return int(hash32(key) % uint32(len(c.shards)))
	}
	return idx
}

func (c *Cluster) ShardCount() int { return len(c.shards) }

func (c *Cluster) findNode(nodeID string) (*node, int, error) {
	nd, ok := c.byID[nodeID]
	if !ok {
		return nil, 0, ErrNodeNotFound
	}
	return nd, c.nodeShard[nodeID], nil
}

// Put appends a put through the owning shard leader and returns its log index.
func (c *Cluster) Put(key, value string) (uint64, error) {
	return c.write(LogEntry{Op: OpPut, Key: key, Value: value})
}

// PutIdempotent is Put with client-request deduplication: a retry of an
// already-applied (clientID, seq) returns the original index without
// appending a new entry.
func (c *Cluster) PutIdempotent(clientID string, seq uint64, key, value string) (uint64, error) {
	return c.write(LogEntry{Op: OpPut, Key: key, Value: value, ClientID: clientID, Seq: seq})
}

// Delete appends a delete through the owning shard leader.
func (c *Cluster) Delete(key string) (uint64, error) {
	return c.write(LogEntry{Op: OpDelete, Key: key})
}

func (c *Cluster) write(e LogEntry) (uint64, error) {
	g := c.shards[c.ShardForKey(e.Key)]
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.leader < 0 || g.leader >= len(g.nodes) {
		return 0, ErrNoLeader
	}
	leader := g.nodes[g.leader]
	if !leader.alive {
		return 0, ErrNoLeader
	}
	if e.ClientID != "" && !leader.partitioned {
		if idx, ok := leader.store.AppliedResult(e.ClientID, e.Seq); ok {
			return idx, nil
		}
	}
	e.Index = leader.lastIndex() + 1
	e.Term = leader.term
	if err := leader.appendLocal(e); err != nil {
		return 0, err
	}
	acks := 1
	var synced []*node
	if !leader.partitioned {
		for _, f := range g.nodes {
			if f == leader || !f.alive || f.partitioned {
				continue
			}
			f.syncFromLeader(leader, e.Index)
			acks++
			synced = append(synced, f)
		}
	}
	if acks < g.quorum() {
		return e.Index, ErrUnavailable
	}
	leader.commitIndex = e.Index
	leader.applyUpToCommit()
	for _, f := range synced {
		if f.commitIndex < e.Index && f.lastIndex() >= e.Index {
			f.commitIndex = e.Index
		}
		f.applyUpToCommit()
	}
	return e.Index, nil
}

// Get reads from the shard leader only (linearizable).
func (c *Cluster) Get(key string) (string, bool, error) {
	g := c.shards[c.ShardForKey(key)]
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.leader < 0 || g.leader >= len(g.nodes) || !g.nodes[g.leader].alive {
		return "", false, ErrNoLeader
	}
	leader := g.nodes[g.leader]
	if leader.partitioned {
		return "", false, ErrNoLeader
	}
	v, ok := leader.store.Get(key)
	return v, ok, nil
}

func (c *Cluster) LeaderID(shard int) (string, error) {
	if shard < 0 || shard >= len(c.shards) {
		return "", ErrShardNotFound
	}
	g := c.shards[shard]
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.leader < 0 || g.leader >= len(g.nodes) || !g.nodes[g.leader].alive {
		return "", ErrNoLeader
	}
	return g.nodes[g.leader].id, nil
}

// CrashNode stops a node: it stops acking/applying and its WAL handle closes.
func (c *Cluster) CrashNode(nodeID string) error {
	nd, shardIdx, err := c.findNode(nodeID)
	if err != nil {
		return err
	}
	g := c.shards[shardIdx]
	g.mu.Lock()
	defer g.mu.Unlock()
	if !nd.alive {
		return nil
	}
	nd.alive = false
	if nd.wal != nil {
		_ = nd.wal.Close()
		nd.wal = nil
	}
	return nil
}

// RestartNode revives a crashed node: snapshot + WAL replay, demotion
// if it was leader, then resync from the current leader.
func (c *Cluster) RestartNode(nodeID string) error {
	nd, shardIdx, err := c.findNode(nodeID)
	if err != nil {
		return err
	}
	g := c.shards[shardIdx]
	g.mu.Lock()
	defer g.mu.Unlock()
	if nd.alive {
		return nil
	}
	nd.alive = true
	nd.partitioned = false
	nd.store = NewKVStore()
	nd.log = nil
	nd.commitIndex = 0
	_ = nd.loadSnapshotFromDir(nd.dir)
	wal, entries, err := OpenWAL(filepath.Join(nd.dir, "wal.log"))
	if err != nil {
		return err
	}
	nd.wal = wal
	nd.log = entries
	if nd.commitIndex < nd.snapshotIndex {
		nd.commitIndex = nd.snapshotIndex
	}
	nd.applyUpToCommit()
	if g.leader >= 0 && g.nodes[g.leader] == nd {
		g.leader = -1
	}
	if g.leader >= 0 && g.leader < len(g.nodes) {
		leader := g.nodes[g.leader]
		if leader.alive && leader != nd && !leader.partitioned {
			nd.term = leader.term
			nd.syncFromLeader(leader, leader.lastIndex())
		}
	}
	return nil
}

// IsolateNode toggles network isolation (partition) for a node.
func (c *Cluster) IsolateNode(nodeID string, isolated bool) error {
	nd, shardIdx, err := c.findNode(nodeID)
	if err != nil {
		return err
	}
	g := c.shards[shardIdx]
	g.mu.Lock()
	defer g.mu.Unlock()
	nd.partitioned = isolated
	return nil
}

// TriggerElection picks the most log-advanced alive, non-partitioned
// voter as the new leader (in a fresh term) and returns its id.
func (c *Cluster) TriggerElection(shard int) (string, error) {
	if shard < 0 || shard >= len(c.shards) {
		return "", ErrShardNotFound
	}
	g := c.shards[shard]
	g.mu.Lock()
	defer g.mu.Unlock()
	var voters []*node
	maxTerm := uint64(0)
	for i, nd := range g.nodes {
		if nd.alive && !nd.partitioned {
			voters = append(voters, nd)
			_ = i
		}
		if nd.term > maxTerm {
			maxTerm = nd.term
		}
	}
	if len(voters) < g.quorum() {
		return "", ErrNoLeader
	}
	sort.Slice(voters, func(a, b int) bool {
		if voters[a].lastTerm() != voters[b].lastTerm() {
			return voters[a].lastTerm() > voters[b].lastTerm()
		}
		if voters[a].lastIndex() != voters[b].lastIndex() {
			return voters[a].lastIndex() > voters[b].lastIndex()
		}
		return voters[a].id < voters[b].id
	})
	candidate := voters[0]
	// Adopt the highest commit index advertised by voters (entries the
	// old leader committed are already applied on a quorum), capped at
	// the candidate's own log, and apply them under the new leader.
	maxCommit := uint64(0)
	for _, v := range voters {
		if v.commitIndex > maxCommit {
			maxCommit = v.commitIndex
		}
	}
	if maxCommit > candidate.commitIndex {
		candidate.commitIndex = maxCommit
		if candidate.commitIndex > candidate.lastIndex() {
			candidate.commitIndex = candidate.lastIndex()
		}
		candidate.applyUpToCommit()
	}
	candidate.term = maxTerm + 1
	for i, nd := range g.nodes {
		if nd.term < candidate.term {
			nd.term = candidate.term
		}
		if nd == candidate {
			g.leader = i
		}
	}
	return candidate.id, nil
}

func (c *Cluster) CommitIndex(nodeID string) (uint64, error) {
	nd, shardIdx, err := c.findNode(nodeID)
	if err != nil {
		return 0, err
	}
	g := c.shards[shardIdx]
	g.mu.Lock()
	defer g.mu.Unlock()
	return nd.commitIndex, nil
}

func (c *Cluster) NodeLog(nodeID string) ([]LogEntry, error) {
	nd, shardIdx, err := c.findNode(nodeID)
	if err != nil {
		return nil, err
	}
	g := c.shards[shardIdx]
	g.mu.Lock()
	defer g.mu.Unlock()
	return append([]LogEntry(nil), nd.log...), nil
}

// SnapshotNode persists node's applied state machine to disk and
// rewrites its WAL keeping only post-snapshot entries. The in-memory
// log is retained so this node can still serve as a sync source.
func (c *Cluster) SnapshotNode(nodeID string) error {
	nd, shardIdx, err := c.findNode(nodeID)
	if err != nil {
		return err
	}
	g := c.shards[shardIdx]
	g.mu.Lock()
	defer g.mu.Unlock()
	if !nd.alive {
		return ErrUnavailable
	}
	nd.applyUpToCommit()
	snap := nd.store.Snapshot()
	data, err := json.Marshal(snapshotFile{Snapshot: snap, Term: nd.term})
	if err != nil {
		return err
	}
	tmp := nd.snapshotPath() + ".tmp"
	if err := os.WriteFile(tmp, data, 0o644); err != nil {
		return err
	}
	if err := os.Rename(tmp, nd.snapshotPath()); err != nil {
		return err
	}
	nd.snapshotIndex = snap.LastIndex
	nd.snapshotTerm = nd.term
	kept := []LogEntry{}
	for _, e := range nd.log {
		if e.Index > snap.LastIndex {
			kept = append(kept, e)
		}
	}
	return nd.rewriteWAL(kept)
}
