package quorums

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"errors"
	"hash/fnv"
	"slices"
	"sync"
)

var (
	// ErrQuorumUnavailable is returned when fewer than R (or W) replicas can satisfy the request.
	ErrQuorumUnavailable = errors.New("quorum unavailable")
	// ErrNotFound is returned when no healthy quorum replica holds the key.
	ErrNotFound = errors.New("key not found")
)

const merkleBuckets = 16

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

type hintedWrite struct {
	targetNode string
	key        string
	val        VersionedValue
}

type nodeState struct {
	id    string
	up    bool
	store map[string]VersionedValue
	hints []hintedWrite
}

// Cluster simulates a multi-node leaderless replicated key-value store.
type Cluster struct {
	mu      sync.Mutex
	cfg     ClusterConfig
	ring    []string
	nodes   map[string]*nodeState
	version int64
}

// NewCluster initializes a Dynamo cluster from cfg.
func NewCluster(cfg ClusterConfig) (*Cluster, error) {
	if cfg.N <= 0 || len(cfg.Nodes) < cfg.N {
		return nil, errors.New("quorums: invalid N or insufficient nodes")
	}
	if cfg.R <= 0 || cfg.R > cfg.N || cfg.W <= 0 || cfg.W > cfg.N {
		return nil, errors.New("quorums: R and W must be in [1, N]")
	}

	ring := slices.Clone(cfg.Nodes)
	nodes := make(map[string]*nodeState, len(ring))
	for _, id := range ring {
		if _, dup := nodes[id]; dup {
			return nil, errors.New("quorums: duplicate node ID")
		}
		nodes[id] = &nodeState{
			id:    id,
			up:    true,
			store: make(map[string]VersionedValue),
		}
	}

	return &Cluster{
		cfg:   cfg,
		ring:  ring,
		nodes: nodes,
	}, nil
}

func fnvKey(s string) uint64 {
	h := fnv.New64a()
	_, _ = h.Write([]byte(s))
	return h.Sum64()
}

func (c *Cluster) preferenceList(key string) []string {
	start := int(fnvKey(key) % uint64(len(c.ring)))
	prefs := make([]string, 0, c.cfg.N)
	for i := 0; i < c.cfg.N; i++ {
		prefs = append(prefs, c.ring[(start+i)%len(c.ring)])
	}
	return prefs
}

// SetNodeHealth marks node as up (true) or down/partitioned (false).
func (c *Cluster) SetNodeHealth(node string, up bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if ns, ok := c.nodes[node]; ok {
		ns.up = up
	}
}

func cloneVV(vv VersionedValue) VersionedValue {
	return VersionedValue{Value: bytes.Clone(vv.Value), Version: vv.Version}
}

func applyVersioned(ns *nodeState, key string, vv VersionedValue) bool {
	if cur, ok := ns.store[key]; ok && cur.Version >= vv.Version {
		return false
	}
	ns.store[key] = cloneVV(vv)
	return true
}

// Put writes key/value to at least W replicas, using hinted handoff if SloppyQuorum is enabled.
func (c *Cluster) Put(key string, value []byte) error {
	c.mu.Lock()
	defer c.mu.Unlock()

	prefs := c.preferenceList(key)
	prefSet := make(map[string]bool, len(prefs))
	var healthyPrefs []*nodeState
	var downPrefs []string

	for _, id := range prefs {
		prefSet[id] = true
		ns := c.nodes[id]
		if ns.up {
			healthyPrefs = append(healthyPrefs, ns)
		} else {
			downPrefs = append(downPrefs, id)
		}
	}

	var fallbacks []*nodeState
	if c.cfg.SloppyQuorum && len(downPrefs) > 0 {
		start := int(fnvKey(key) % uint64(len(c.ring)))
		for offset := 0; offset < len(c.ring)-c.cfg.N; offset++ {
			id := c.ring[(start+c.cfg.N+offset)%len(c.ring)]
			if prefSet[id] {
				continue
			}
			ns := c.nodes[id]
			if ns.up {
				fallbacks = append(fallbacks, ns)
				if len(fallbacks) == len(downPrefs) {
					break
				}
			}
		}
	}

	totalAvailable := len(healthyPrefs) + len(fallbacks)
	if totalAvailable < c.cfg.W {
		return ErrQuorumUnavailable
	}

	c.version++
	vv := VersionedValue{Value: bytes.Clone(value), Version: c.version}

	for _, ns := range healthyPrefs {
		applyVersioned(ns, key, vv)
	}
	for i, fb := range fallbacks {
		fb.hints = append(fb.hints, hintedWrite{
			targetNode: downPrefs[i],
			key:        key,
			val:        cloneVV(vv),
		})
	}
	return nil
}

// Get reads from healthy replicas (requiring >= R) and performs read repair on stale responders.
func (c *Cluster) Get(key string) (VersionedValue, error) {
	c.mu.Lock()
	defer c.mu.Unlock()

	prefs := c.preferenceList(key)
	var healthy []*nodeState
	for _, id := range prefs {
		if c.nodes[id].up {
			healthy = append(healthy, c.nodes[id])
		}
	}
	if len(healthy) < c.cfg.R {
		return VersionedValue{}, ErrQuorumUnavailable
	}

	found := false
	var best VersionedValue
	for _, ns := range healthy {
		if vv, ok := ns.store[key]; ok {
			if !found || vv.Version > best.Version {
				best = vv
				found = true
			}
		}
	}
	if !found {
		return VersionedValue{}, ErrNotFound
	}

	// Read repair any healthy replica that lacks the latest version
	for _, ns := range healthy {
		cur, ok := ns.store[key]
		if !ok || cur.Version < best.Version {
			applyVersioned(ns, key, best)
		}
	}
	return cloneVV(best), nil
}

// FlushHints delivers stored hinted-handoff writes to recovered owners.
func (c *Cluster) FlushHints() int {
	c.mu.Lock()
	defer c.mu.Unlock()

	delivered := 0
	for _, id := range c.ring {
		ns := c.nodes[id]
		if !ns.up || len(ns.hints) == 0 {
			continue
		}
		var remaining []hintedWrite
		for _, h := range ns.hints {
			target := c.nodes[h.targetNode]
			if target != nil && target.up {
				applyVersioned(target, h.key, h.val)
				delivered++
			} else {
				remaining = append(remaining, h)
			}
		}
		ns.hints = remaining
	}
	return delivered
}

func bucketOf(key string) int {
	return int(fnvKey(key) % merkleBuckets)
}

func (c *Cluster) isSharedOwner(key, nodeA, nodeB string) bool {
	hasA, hasB := false, false
	for _, id := range c.preferenceList(key) {
		if id == nodeA {
			hasA = true
		}
		if id == nodeB {
			hasB = true
		}
	}
	return hasA && hasB
}

func (c *Cluster) buildMerkleTree(ns *nodeState, nodeA, nodeB string) [2 * merkleBuckets][32]byte {
	var tree [2 * merkleBuckets][32]byte
	var bucketKeys [merkleBuckets][]string
	for k := range ns.store {
		if !c.isSharedOwner(k, nodeA, nodeB) {
			continue
		}
		b := bucketOf(k)
		bucketKeys[b] = append(bucketKeys[b], k)
	}
	for b := 0; b < merkleBuckets; b++ {
		slices.Sort(bucketKeys[b])
		h := sha256.New()
		for _, k := range bucketKeys[b] {
			vv := ns.store[k]
			var hdr [16]byte
			binary.BigEndian.PutUint64(hdr[0:8], uint64(len(k)))
			binary.BigEndian.PutUint64(hdr[8:16], uint64(vv.Version))
			_, _ = h.Write(hdr[:])
			_, _ = h.Write([]byte(k))
			var vlen [8]byte
			binary.BigEndian.PutUint64(vlen[:], uint64(len(vv.Value)))
			_, _ = h.Write(vlen[:])
			_, _ = h.Write(vv.Value)
		}
		copy(tree[merkleBuckets+b][:], h.Sum(nil))
	}
	for idx := merkleBuckets - 1; idx >= 1; idx-- {
		h := sha256.New()
		_, _ = h.Write(tree[idx*2][:])
		_, _ = h.Write(tree[idx*2+1][:])
		copy(tree[idx][:], h.Sum(nil))
	}
	return tree
}

func diffMerkleBuckets(tA, tB *[2 * merkleBuckets][32]byte, idx int, out *[]int) {
	if tA[idx] == tB[idx] {
		return
	}
	if idx >= merkleBuckets {
		*out = append(*out, idx-merkleBuckets)
		return
	}
	diffMerkleBuckets(tA, tB, idx*2, out)
	diffMerkleBuckets(tA, tB, idx*2+1, out)
}

// AntiEntropySync compares Merkle trees between nodeA and nodeB and repairs divergent keys
// whose preference list includes both nodeA and nodeB.
func (c *Cluster) AntiEntropySync(nodeA, nodeB string) int {
	c.mu.Lock()
	defer c.mu.Unlock()

	if nodeA == nodeB {
		return 0
	}
	a, okA := c.nodes[nodeA]
	b, okB := c.nodes[nodeB]
	if !okA || !okB || !a.up || !b.up {
		return 0
	}

	tA := c.buildMerkleTree(a, nodeA, nodeB)
	tB := c.buildMerkleTree(b, nodeA, nodeB)
	var diffBuckets []int
	diffMerkleBuckets(&tA, &tB, 1, &diffBuckets)
	if len(diffBuckets) == 0 {
		return 0
	}

	bucketSet := make(map[int]bool, len(diffBuckets))
	for _, bk := range diffBuckets {
		bucketSet[bk] = true
	}

	keys := make(map[string]bool)
	for k := range a.store {
		if bucketSet[bucketOf(k)] && c.isSharedOwner(k, nodeA, nodeB) {
			keys[k] = true
		}
	}
	for k := range b.store {
		if bucketSet[bucketOf(k)] && c.isSharedOwner(k, nodeA, nodeB) {
			keys[k] = true
		}
	}

	repaired := 0
	for k := range keys {
		va, hasA := a.store[k]
		vb, hasB := b.store[k]
		switch {
		case hasA && !hasB:
			if applyVersioned(b, k, va) {
				repaired++
			}
		case !hasA && hasB:
			if applyVersioned(a, k, vb) {
				repaired++
			}
		case hasA && hasB && va.Version != vb.Version:
			if va.Version > vb.Version {
				if applyVersioned(b, k, va) {
					repaired++
				}
			} else {
				if applyVersioned(a, k, vb) {
					repaired++
				}
			}
		}
	}
	return repaired
}

// DirectRead inspects raw local storage on a specific node.
func (c *Cluster) DirectRead(node, key string) (VersionedValue, bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	ns, ok := c.nodes[node]
	if !ok {
		return VersionedValue{}, false
	}
	vv, exists := ns.store[key]
	if !exists {
		return VersionedValue{}, false
	}
	return cloneVV(vv), true
}
