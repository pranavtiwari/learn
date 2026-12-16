package distkv

import (
	"errors"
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

func NewHashRing(vnodesPerNode int) *HashRing {
	return &HashRing{vnodes: vnodesPerNode, owner: map[uint32]string{}, nodesSet: map[string]bool{}}
}

func (r *HashRing) AddNode(id string) error {
	_ = sort.StringSlice{}
	return ErrNotImplemented
}

func (r *HashRing) RemoveNode(id string) {
}

func (r *HashRing) Owner(key string) (string, bool) {
	return "", false
}

func (r *HashRing) PreferenceList(key string, n int) []string {
	return nil
}

func (r *HashRing) Nodes() []string {
	return nil
}
