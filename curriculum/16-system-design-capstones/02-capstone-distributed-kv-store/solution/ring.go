package distkv

import (
	"errors"
	"fmt"
	"hash/fnv"
	"sort"
	"sync"
)

var (
	ErrNotImplemented = errors.New("TODO: not implemented")
	ErrUnavailable    = errors.New("shard unavailable: quorum unreachable")
	ErrNoLeader       = errors.New("shard has no live leader")
	ErrNodeNotFound   = errors.New("node not found")
	ErrShardNotFound  = errors.New("shard not found")
	ErrInvalidInput   = errors.New("invalid input")
)

// HashRing is a virtual-node consistent hash ring (FNV-1a 32-bit tokens).
type HashRing struct {
	mu       sync.RWMutex
	vnodes   int
	tokens   []uint32
	owner    map[uint32]string
	nodesSet map[string]bool
}

func hash32(s string) uint32 {
	h := fnv.New32a()
	_, _ = h.Write([]byte(s))
	return h.Sum32()
}

// NewHashRing creates an empty ring; vnodesPerNode <= 0 defaults to 64.
func NewHashRing(vnodesPerNode int) *HashRing {
	if vnodesPerNode <= 0 {
		vnodesPerNode = 64
	}
	return &HashRing{
		vnodes:   vnodesPerNode,
		owner:    map[uint32]string{},
		nodesSet: map[string]bool{},
	}
}

func (r *HashRing) insertToken(tok uint32, id string) {
	for {
		if existing, taken := r.owner[tok]; !taken || existing == id {
			break
		}
		tok++ // linear-probe past a collision with another node's token
	}
	if _, exists := r.owner[tok]; exists {
		return
	}
	r.owner[tok] = id
	idx := sort.Search(len(r.tokens), func(i int) bool { return r.tokens[i] >= tok })
	r.tokens = append(r.tokens, 0)
	copy(r.tokens[idx+1:], r.tokens[idx:])
	r.tokens[idx] = tok
}

// AddNode registers id with vnodesPerNode virtual tokens. Adding an
// existing node is a no-op.
func (r *HashRing) AddNode(id string) error {
	if id == "" {
		return fmt.Errorf("%w: empty node id", ErrInvalidInput)
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.nodesSet[id] {
		return nil
	}
	r.nodesSet[id] = true
	for i := 0; i < r.vnodes; i++ {
		r.insertToken(hash32(fmt.Sprintf("%s#%d", id, i)), id)
	}
	return nil
}

// RemoveNode drops all tokens owned by id.
func (r *HashRing) RemoveNode(id string) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if !r.nodesSet[id] {
		return
	}
	delete(r.nodesSet, id)
	kept := r.tokens[:0]
	for _, tok := range r.tokens {
		if r.owner[tok] == id {
			delete(r.owner, tok)
		} else {
			kept = append(kept, tok)
		}
	}
	r.tokens = kept
}

func (r *HashRing) successorIndex(key string) int {
	h := hash32(key)
	idx := sort.Search(len(r.tokens), func(i int) bool { return r.tokens[i] >= h })
	if idx == len(r.tokens) {
		idx = 0
	}
	return idx
}

// Owner returns the node responsible for key (successor token, wraparound).
func (r *HashRing) Owner(key string) (string, bool) {
	r.mu.RLock()
	defer r.mu.RUnlock()
	if len(r.tokens) == 0 {
		return "", false
	}
	return r.owner[r.tokens[r.successorIndex(key)]], true
}

// PreferenceList walks successors from key's owner collecting distinct
// nodes until n are found or the ring is exhausted.
func (r *HashRing) PreferenceList(key string, n int) []string {
	r.mu.RLock()
	defer r.mu.RUnlock()
	if n <= 0 || len(r.tokens) == 0 {
		return nil
	}
	out := []string{}
	seen := map[string]bool{}
	start := r.successorIndex(key)
	for step := 0; step < len(r.tokens) && len(out) < n; step++ {
		id := r.owner[r.tokens[(start+step)%len(r.tokens)]]
		if !seen[id] {
			seen[id] = true
			out = append(out, id)
		}
	}
	return out
}

// Nodes returns the registered node ids sorted.
func (r *HashRing) Nodes() []string {
	r.mu.RLock()
	defer r.mu.RUnlock()
	out := make([]string, 0, len(r.nodesSet))
	for id := range r.nodesSet {
		out = append(out, id)
	}
	sort.Strings(out)
	return out
}
