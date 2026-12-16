package consistenthash

import (
	"crypto/sha256"
	"encoding/binary"
	"fmt"
	"slices"
	"sort"
	"sync"
)

// Ring implements consistent hashing with virtual nodes.
type Ring struct {
	mu          sync.RWMutex
	vnodes      int
	ring        []uint32
	vnodeToNode map[uint32]string
	nodes       map[string]struct{}
}

// NewRing creates a new consistent hash ring.
func NewRing(vnodes int) *Ring {
	if vnodes <= 0 {
		vnodes = 100
	}
	return &Ring{
		vnodes:      vnodes,
		vnodeToNode: make(map[uint32]string),
		nodes:       make(map[string]struct{}),
	}
}

func hashKey(s string) uint32 {
	sum := sha256.Sum256([]byte(s))
	return binary.BigEndian.Uint32(sum[:4])
}

// AddNode adds a physical node and its virtual nodes to the ring (idempotent).
func (r *Ring) AddNode(node string) {
	r.mu.Lock()
	defer r.mu.Unlock()

	if _, exists := r.nodes[node]; exists {
		return
	}
	r.nodes[node] = struct{}{}

	for i := 0; i < r.vnodes; i++ {
		h := hashKey(fmt.Sprintf("%s#%d", node, i))
		for salt := 0; ; salt++ {
			if _, collision := r.vnodeToNode[h]; !collision {
				break
			}
			if salt < 64 {
				h = hashKey(fmt.Sprintf("%s#%d#%d", node, i, salt))
			} else {
				h++
			}
		}
		r.vnodeToNode[h] = node
		r.ring = append(r.ring, h)
	}
	slices.Sort(r.ring)
}

// RemoveNode removes a physical node and all its virtual nodes from the ring.
func (r *Ring) RemoveNode(node string) {
	r.mu.Lock()
	defer r.mu.Unlock()

	if _, exists := r.nodes[node]; !exists {
		return
	}
	delete(r.nodes, node)

	filtered := r.ring[:0]
	for _, h := range r.ring {
		if r.vnodeToNode[h] == node {
			delete(r.vnodeToNode, h)
		} else {
			filtered = append(filtered, h)
		}
	}
	r.ring = filtered
}

func (r *Ring) searchIndex(key string) int {
	h := hashKey(key)
	idx := sort.Search(len(r.ring), func(i int) bool {
		return r.ring[i] >= h
	})
	if idx == len(r.ring) {
		idx = 0
	}
	return idx
}

// GetNode returns the primary physical node responsible for key.
func (r *Ring) GetNode(key string) (string, bool) {
	r.mu.RLock()
	defer r.mu.RUnlock()

	if len(r.ring) == 0 {
		return "", false
	}
	idx := r.searchIndex(key)
	return r.vnodeToNode[r.ring[idx]], true
}

// GetNodes returns up to count distinct physical nodes walking clockwise from hash(key).
func (r *Ring) GetNodes(key string, count int) []string {
	r.mu.RLock()
	defer r.mu.RUnlock()

	if len(r.ring) == 0 || count <= 0 {
		return nil
	}

	target := count
	if target > len(r.nodes) {
		target = len(r.nodes)
	}

	start := r.searchIndex(key)
	result := make([]string, 0, target)
	seen := make(map[string]struct{}, target)

	for step := 0; step < len(r.ring) && len(result) < target; step++ {
		node := r.vnodeToNode[r.ring[(start+step)%len(r.ring)]]
		if _, dup := seen[node]; !dup {
			seen[node] = struct{}{}
			result = append(result, node)
		}
	}
	return result
}
