package quorums

import "errors"

var (
	// ErrQuorumUnavailable is returned when fewer than R (or W) replicas can satisfy the request.
	ErrQuorumUnavailable = errors.New("quorum unavailable")
	// ErrNotFound is returned when no healthy quorum replica holds the key.
	ErrNotFound = errors.New("key not found")

	errNotImplemented = errors.New("TODO: not implemented")
)

// VersionedValue stores a payload tagged with a monotonic causal version.
type VersionedValue struct {
	Value   []byte
	Version int64
}

// ClusterConfig configures a simulated Dynamo-style quorum cluster.
type ClusterConfig struct {
	Nodes        []string
	N            int
	R            int
	W            int
	SloppyQuorum bool
}

// Cluster simulates a multi-node leaderless replicated key-value store.
type Cluster struct{}

// NewCluster initializes a Dynamo cluster from cfg.
func NewCluster(cfg ClusterConfig) (*Cluster, error) {
	return nil, errNotImplemented
}

// SetNodeHealth marks node as up (true) or down/partitioned (false).
func (c *Cluster) SetNodeHealth(node string, up bool) {}

// Put writes key/value to at least W replicas, using hinted handoff if SloppyQuorum is enabled.
func (c *Cluster) Put(key string, value []byte) error {
	return errNotImplemented
}

// Get reads from healthy replicas (requiring >= R) and performs read repair on stale responders.
func (c *Cluster) Get(key string) (VersionedValue, error) {
	return VersionedValue{}, errNotImplemented
}

// FlushHints delivers stored hinted-handoff writes to recovered owners.
func (c *Cluster) FlushHints() int {
	return 0
}

// AntiEntropySync compares Merkle trees between nodeA and nodeB and repairs divergent keys.
func (c *Cluster) AntiEntropySync(nodeA, nodeB string) int {
	return 0
}

// DirectRead inspects raw local storage on a specific node (for testing read-repair & sync).
func (c *Cluster) DirectRead(node, key string) (VersionedValue, bool) {
	return VersionedValue{}, false
}
