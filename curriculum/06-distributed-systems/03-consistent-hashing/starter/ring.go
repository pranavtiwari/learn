package consistenthash

import "sync"

// Ring implements consistent hashing with virtual nodes.
type Ring struct {
	mu     sync.RWMutex
	vnodes int
	// TODO: add ring state (sorted hashes, vnode->node map, physical node set)
}

// NewRing creates a new consistent hash ring.
// If vnodes <= 0, default to 100 virtual nodes per physical node.
func NewRing(vnodes int) *Ring {
	if vnodes <= 0 {
		vnodes = 100
	}
	return &Ring{vnodes: vnodes}
}

// AddNode adds a physical node and its virtual nodes to the ring (idempotent).
func (r *Ring) AddNode(node string) {
	// TODO: implement
}

// RemoveNode removes a physical node and all its virtual nodes from the ring.
func (r *Ring) RemoveNode(node string) {
	// TODO: implement
}

// GetNode returns the primary physical node responsible for key.
// Returns ("", false) if the ring has no nodes.
func (r *Ring) GetNode(key string) (string, bool) {
	// TODO: implement
	return "", false
}

// GetNodes returns up to count distinct physical nodes walking clockwise
// from hash(key), suitable as a replication preference list.
func (r *Ring) GetNodes(key string, count int) []string {
	// TODO: implement
	return nil
}
