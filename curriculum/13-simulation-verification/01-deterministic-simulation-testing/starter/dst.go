package dst

import (
	"errors"
	"math/rand"
)

// ErrNotImplemented marks starter stubs that still need an implementation.
var ErrNotImplemented = errors.New("dst: not implemented")

// ---------------------------------------------------------------------------
// Clock: a monotonic virtual clock (integer ticks, no wall time).
// ---------------------------------------------------------------------------

// Clock is a virtual clock measured in integer ticks. It never moves
// backwards: Advance treats a negative delta as 0 and Set only moves forward.
type Clock struct {
	now int64
}

// NewClock creates a Clock at tick 0.
func NewClock() *Clock {
	// TODO: implement
	return &Clock{}
}

// Now returns the current tick.
func (c *Clock) Now() int64 {
	// TODO: implement
	return 0
}

// Advance moves the clock forward by delta ticks. A negative delta is
// treated as 0 (no-op).
func (c *Clock) Advance(delta int64) {
	// TODO: implement (negative delta is a no-op)
}

// Set moves the clock to t, but only forward: if t <= now it is a no-op.
func (c *Clock) Set(t int64) {
	// TODO: implement (backward moves are a no-op)
}

// ---------------------------------------------------------------------------
// Message & Stats
// ---------------------------------------------------------------------------

// Message is one queued packet in the simulated network.
type Message struct {
	From      string
	To        string
	Payload   []byte
	SentAt    int64
	DeliverAt int64
	Seq       uint64
}

// Stats counts network events. Sent counts Send calls; Dropped counts
// messages discarded by the random drop roll at send time; Duplicated
// counts extra copies queued by the duplicate roll; PartitionDropped
// counts queued messages discarded at delivery time because sender and
// receiver were in different partition groups; Delivered counts messages
// handed to a registered handler (including copies a CrashableNode then
// drops internally).
type Stats struct {
	Sent             uint64
	Delivered        uint64
	Dropped          uint64
	Duplicated       uint64
	PartitionDropped uint64
}

// ---------------------------------------------------------------------------
// Network: seeded, fault-injecting, single-process message transport.
// ---------------------------------------------------------------------------

type queuedMsg struct {
	msg Message
}

// Network delivers messages between named endpoints in discrete ticks.
// All randomness (latency, drop, duplicate rolls) is drawn from the single
// *rand.Rand supplied at construction — never the global PRNG, never the
// wall clock. The tuning fields MinLatency/MaxLatency/DropProb/DupProb are
// exported so tests can reconfigure the network between sends; values are
// clamped at send time (negative latency -> 0, probabilities -> [0,1],
// MaxLatency < MinLatency -> latency == MinLatency).
type Network struct {
	MinLatency int64
	MaxLatency int64
	DropProb   float64
	DupProb    float64

	rng      *rand.Rand
	groups   map[string]int
	handlers map[string]func(from string, payload []byte)
	queue    []queuedMsg
	seq      uint64
	now      int64
	stats    Stats
}

// NewNetwork creates a Network using rng for every random draw. A nil rng is
// replaced with a deterministic rand seeded with 1.
func NewNetwork(rng *rand.Rand, minLatency, maxLatency int64, dropProb, dupProb float64) *Network {
	// TODO: implement (a nil rng must be replaced with rand.New(rand.NewSource(1)))
	_ = rng
	return &Network{
		MinLatency: minLatency,
		MaxLatency: maxLatency,
		DropProb:   dropProb,
		DupProb:    dupProb,
		rng:        rng,
		groups:     make(map[string]int),
		handlers:   make(map[string]func(from string, payload []byte)),
	}
}

// Register attaches handler to node, replacing any previous handler. The
// handler is invoked synchronously during Tick when a message for node
// becomes due.
func (n *Network) Register(node string, handler func(from string, payload []byte)) {
	// TODO: implement
}

// Send enqueues a copy of payload from->to. Random draws happen in a fixed
// order from the network's single RNG: latency, then drop roll, then (only
// if not dropped) duplicate roll. A dropped message is counted in
// Stats.Dropped and never queued; a duplicated message queues one extra
// copy (counted in Stats.Duplicated) with the same DeliverAt.
func (n *Network) Send(from, to string, payload []byte) {
	// TODO: implement (latency roll, drop roll, duplicate roll; copy payload)
}

// Tick advances the network clock by one tick and delivers every queued
// message with DeliverAt <= now, in Seq order. A snapshot of due messages
// is taken before any handler runs. Partition membership is checked at
// delivery time; a message for a node with no registered handler is
// discarded silently and is not counted as delivered.
func (n *Network) Tick() {
	// TODO: implement (snapshot due messages first, then deliver in Seq order)
}

// Now returns the network's current tick.
func (n *Network) Now() int64 {
	// TODO: implement
	return 0
}

// Partition assigns group numbers to nodes (a copy is stored). Nodes not
// listed are in group 0.
func (n *Network) Partition(groups map[string]int) {
	// TODO: implement (store a copy of groups)
}

// Heal clears all partition groups (everyone in group 0).
func (n *Network) Heal() {
	// TODO: implement
}

// InSameGroup reports whether a and b are in the same partition group.
// Unlisted nodes are group 0.
func (n *Network) InSameGroup(a, b string) bool {
	// TODO: implement
	return true
}

// Stats returns a copy of the network counters.
func (n *Network) Stats() Stats {
	// TODO: implement
	return Stats{}
}

// Pending returns the number of queued (not yet delivered/dropped) messages.
func (n *Network) Pending() int {
	// TODO: implement
	return 0
}

// ---------------------------------------------------------------------------
// Sim: one seeded RNG + virtual clock + network, advanced in lockstep.
// ---------------------------------------------------------------------------

// Sim bundles a deterministic clock and network sharing a single seeded
// RNG. Defaults: latency 1..3 ticks, no drops, no duplicates. Tune via
// sim.Network.<field> before sending.
type Sim struct {
	Network *Network
	Clock   *Clock

	rng  *rand.Rand
	seed int64
}

// NewSim creates a simulation whose every random draw comes from one
// *rand.Rand seeded with seed.
func NewSim(seed int64) *Sim {
	// TODO: implement the Tick/Run loop. Wiring (one seeded RNG shared by
	// the Sim and its Network, defaults latency 1..3, no drops/dups) is
	// provided so the starter compiles and constructs cleanly.
	rng := rand.New(rand.NewSource(seed))
	s := &Sim{Clock: NewClock(), rng: rng, seed: seed}
	s.Network = NewNetwork(rng, 1, 3, 0, 0)
	return s
}

// Tick advances virtual time by one tick: the clock advances and the
// network delivers due messages.
func (s *Sim) Tick() {
	// TODO: implement
}

// Run advances the simulation by ticks ticks; ticks <= 0 is a no-op.
func (s *Sim) Run(ticks int) {
	// TODO: implement
}

// Now returns the current virtual tick.
func (s *Sim) Now() int64 {
	// TODO: implement
	return 0
}

// Seed returns the seed the simulation was created with.
func (s *Sim) Seed() int64 {
	// TODO: implement
	return 0
}

// RNG returns the simulation's single RNG (also used by its Network).
func (s *Sim) RNG() *rand.Rand {
	// TODO: implement
	return nil
}

// ---------------------------------------------------------------------------
// CrashableNode: crash-restart injection around a message handler.
// ---------------------------------------------------------------------------

// CrashableNode wraps a handler so messages delivered while Crashed are
// silently dropped.
type CrashableNode struct {
	ID      string
	Crashed bool
	Handler func(from string, payload []byte)
}

// NewCrashableNode creates a node in the running (not crashed) state.
func NewCrashableNode(id string) *CrashableNode {
	// TODO: implement
	return &CrashableNode{ID: id}
}

// WrapHandler returns a handler that drops messages while the node is
// crashed and otherwise forwards to h (which may be nil).
func (n *CrashableNode) WrapHandler(h func(from string, payload []byte)) func(from string, payload []byte) {
	// TODO: implement
	return func(from string, payload []byte) {}
}

// Crash marks the node crashed; its handler drops everything.
func (n *CrashableNode) Crash() {
	// TODO: implement
}

// Restart marks the node running again.
func (n *CrashableNode) Restart() {
	// TODO: implement
}

// IsCrashed reports whether the node is crashed.
func (n *CrashableNode) IsCrashed() bool {
	// TODO: implement
	return false
}

// RegisterCrashable registers node on the network with a handler that reads
// node.Crashed and node.Handler at delivery time.
func (n *Network) RegisterCrashable(node *CrashableNode) {
	// TODO: implement
}

// ---------------------------------------------------------------------------
// LogCluster: a tiny leader-replicated log used as the system under test.
// ---------------------------------------------------------------------------

// LogNode is one replica's view of the replicated log. Log[i] is the entry
// at index i. Leader is the cluster's leaderID as known to this node.
type LogNode struct {
	ID     string
	Log    []string
	Leader string
}

// LogCluster replicates a leader's append-only log to followers over a Sim.
// Wire format: each broadcast payload is "<index>:<entry>". Followers only
// accept payloads from leaderID, dedupe/replace by index, and buffer
// out-of-order entries until gaps fill.
type LogCluster struct {
	// DropFirstBroadcast is a planted-bug knob: when true, the next Append
	// still appends locally on the leader but silently skips its broadcast
	// (once, clearing the flag). BroadcastAll is unaffected.
	DropFirstBroadcast bool

	sim      *Sim
	nodes    map[string]*LogNode
	order    []string
	leaderID string
	pending  map[string]map[int]string
}

// NewLogCluster creates one LogNode per id (in the given order) and registers
// a replication handler for each on sim's network. If sim is nil, a
// deterministic NewSim(1) is used.
func NewLogCluster(sim *Sim, nodeIDs []string, leaderID string) *LogCluster {
	// TODO: implement Append/BroadcastAll replication. Node creation and
	// handler registration are wired so the starter constructs cleanly.
	if sim == nil {
		sim = NewSim(1)
	}
	c := &LogCluster{
		sim:      sim,
		nodes:    make(map[string]*LogNode),
		leaderID: leaderID,
		pending:  make(map[string]map[int]string),
	}
	for _, id := range nodeIDs {
		if _, dup := c.nodes[id]; dup {
			continue
		}
		c.nodes[id] = &LogNode{ID: id, Leader: leaderID}
		c.order = append(c.order, id)
		c.pending[id] = make(map[int]string)
	}
	for _, id := range c.order {
		nodeID := id
		sim.Network.Register(nodeID, func(from string, payload []byte) {
			c.onAppend(nodeID, from, payload)
		})
	}
	return c
}

func encodeEntry(idx int, entry string) []byte {
	// TODO: implement ("<idx>:<entry>")
	return nil
}

func decodeEntry(payload []byte) (int, string, bool) {
	// TODO: implement (split on first ':')
	return 0, "", false
}

// onAppend applies one replication payload to nodeID, ignoring anything not
// sent by the leader or not in wire format.
func (c *LogCluster) onAppend(nodeID, from string, payload []byte) {
	// TODO: implement
}

// applyEntry inserts entry at idx, buffering it if earlier indexes are still
// missing, then drains any now-consecutive buffered entries.
func (c *LogCluster) applyEntry(nodeID string, idx int, entry string) {
	// TODO: implement
}

// Append appends entry to the leader's log and broadcasts it to every other
// node (in cluster order). If DropFirstBroadcast is set, the broadcast is
// skipped once and the flag cleared (planted bug).
func (c *LogCluster) Append(entry string) {
	// TODO: implement
}

// BroadcastAll re-sends the leader's entire log, in index order, to every
// other node. It is unaffected by DropFirstBroadcast.
func (c *LogCluster) BroadcastAll() {
	// TODO: implement
}

// Node returns the LogNode for id, or nil if unknown.
func (c *LogCluster) Node(id string) *LogNode {
	// TODO: implement
	return nil
}

// LogsEqual reports whether every node's log is identical (nil and empty
// logs compare equal).
func (c *LogCluster) LogsEqual() bool {
	// TODO: implement
	return false
}

func equalStringSlices(a, b []string) bool {
	// TODO: implement
	return false
}
