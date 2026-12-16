package distkv

import "sync"

// Cluster is a multi-shard Raft-replicated KV store simulated in-process.
type Cluster struct {
	dir       string
	shards    []*shardGroup
	ring      *HashRing
	replicas  int
	byID      map[string]*node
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

// NewCluster creates numShards shard groups with replicas nodes each under dir.
func NewCluster(dir string, numShards, replicas int) (*Cluster, error) {
	return nil, ErrNotImplemented
}

func (c *Cluster) ShardForKey(key string) int {
	return 0
}

func (c *Cluster) ShardCount() int {
	return 0
}

func (c *Cluster) Put(key, value string) (uint64, error) {
	return 0, ErrNotImplemented
}

func (c *Cluster) PutIdempotent(clientID string, seq uint64, key, value string) (uint64, error) {
	return 0, ErrNotImplemented
}

func (c *Cluster) Delete(key string) (uint64, error) {
	return 0, ErrNotImplemented
}

// Get reads from the shard leader only (linearizable).
func (c *Cluster) Get(key string) (string, bool, error) {
	return "", false, ErrNotImplemented
}

func (c *Cluster) LeaderID(shard int) (string, error) {
	return "", ErrNotImplemented
}

func (c *Cluster) CrashNode(nodeID string) error {
	return ErrNotImplemented
}

func (c *Cluster) RestartNode(nodeID string) error {
	return ErrNotImplemented
}

func (c *Cluster) IsolateNode(nodeID string, isolated bool) error {
	return ErrNotImplemented
}

func (c *Cluster) TriggerElection(shard int) (string, error) {
	return "", ErrNotImplemented
}

func (c *Cluster) CommitIndex(nodeID string) (uint64, error) {
	return 0, ErrNotImplemented
}

func (c *Cluster) NodeLog(nodeID string) ([]LogEntry, error) {
	return nil, ErrNotImplemented
}

func (c *Cluster) SnapshotNode(nodeID string) error {
	return ErrNotImplemented
}
