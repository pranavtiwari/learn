package dst

import (
	"errors"
	"fmt"
	"math/rand"
	"sort"
	"strconv"
	"strings"
)

// ErrNotImplemented is returned/used by starter stubs; the reference
// implementation never triggers it.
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
	return &Clock{}
}

// Now returns the current tick.
func (c *Clock) Now() int64 {
	return c.now
}

// Advance moves the clock forward by delta ticks. A negative delta is
// treated as 0 (no-op).
func (c *Clock) Advance(delta int64) {
	if delta < 0 {
		delta = 0
	}
	c.now += delta
}

// Set moves the clock to t, but only forward: if t <= now it is a no-op.
func (c *Clock) Set(t int64) {
	if t > c.now {
		c.now = t
	}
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
	clock    *Clock
	groups   map[string]int
	handlers map[string]func(from string, payload []byte)
	queue    []queuedMsg
	seq      uint64
	stats    Stats
}

// NewNetwork creates a Network using rng for every random draw. A nil rng is
// replaced with a deterministic rand seeded with 1.
func NewNetwork(rng *rand.Rand, minLatency, maxLatency int64, dropProb, dupProb float64) *Network {
	if rng == nil {
		rng = rand.New(rand.NewSource(1))
	}
	return &Network{
		MinLatency: minLatency,
		MaxLatency: maxLatency,
		DropProb:   dropProb,
		DupProb:    dupProb,
		rng:        rng,
		clock:      NewClock(),
		groups:     make(map[string]int),
		handlers:   make(map[string]func(from string, payload []byte)),
	}
}

// ensureInit lazily initializes maps/rng/clock so a zero-value Network also works.
func (n *Network) ensureInit() {
	if n.rng == nil {
		n.rng = rand.New(rand.NewSource(1))
	}
	if n.clock == nil {
		n.clock = NewClock()
	}
	if n.groups == nil {
		n.groups = make(map[string]int)
	}
	if n.handlers == nil {
		n.handlers = make(map[string]func(from string, payload []byte))
	}
}

func clamp01(x float64) float64 {
	if x < 0 {
		return 0
	}
	if x > 1 {
		return 1
	}
	return x
}

// Register attaches handler to node, replacing any previous handler. The
// handler is invoked synchronously during Tick when a message for node
// becomes due.
func (n *Network) Register(node string, handler func(from string, payload []byte)) {
	n.ensureInit()
	n.handlers[node] = handler
}

// Send enqueues a copy of payload from->to. Random draws happen in a fixed
// order from the network's single RNG: latency, then drop roll, then (only
// if not dropped) duplicate roll. A dropped message is counted in
// Stats.Dropped and never queued; a duplicated message queues one extra
// copy (counted in Stats.Duplicated) with the same DeliverAt.
func (n *Network) Send(from, to string, payload []byte) {
	n.ensureInit()
	minLat := n.MinLatency
	if minLat < 0 {
		minLat = 0
	}
	maxLat := n.MaxLatency
	if maxLat < minLat {
		maxLat = minLat
	}
	var latency int64
	if maxLat > minLat {
		latency = minLat + n.rng.Int63n(maxLat-minLat+1)
	} else {
		latency = minLat
	}

	n.seq++
	n.stats.Sent++
	now := n.clock.Now()
	cp := append([]byte(nil), payload...)
	msg := Message{
		From:      from,
		To:        to,
		Payload:   cp,
		SentAt:    now,
		DeliverAt: now + latency,
		Seq:       n.seq,
	}

	if n.rng.Float64() < clamp01(n.DropProb) {
		n.stats.Dropped++
		return
	}
	n.queue = append(n.queue, queuedMsg{msg: msg})
	if n.rng.Float64() < clamp01(n.DupProb) {
		n.stats.Duplicated++
		dupMsg := msg
		dupMsg.Payload = append([]byte(nil), payload...)
		n.queue = append(n.queue, queuedMsg{msg: dupMsg})
	}
}

// Tick advances the network clock by one tick and delivers every queued
// message with DeliverAt <= now, in Seq order (stable for duplicates).
// A snapshot of due messages is taken before any handler runs, so messages
// sent by handlers during delivery wait until the next Tick even when
// MinLatency == 0 — this prevents same-tick infinite loops. Partition
// membership is checked at delivery time: a message whose endpoints are in
// different groups is discarded and counted in Stats.PartitionDropped. A
// message for a node with no registered handler is discarded silently and
// is not counted as delivered.
func (n *Network) Tick() {
	n.ensureInit()
	n.clock.Advance(1)
	now := n.clock.Now()

	var due, remaining []queuedMsg
	for _, q := range n.queue {
		if q.msg.DeliverAt <= now {
			due = append(due, q)
		} else {
			remaining = append(remaining, q)
		}
	}
	n.queue = remaining

	sort.SliceStable(due, func(i, j int) bool { return due[i].msg.Seq < due[j].msg.Seq })

	for _, q := range due {
		m := q.msg
		if !n.InSameGroup(m.From, m.To) {
			n.stats.PartitionDropped++
			continue
		}
		h := n.handlers[m.To]
		if h == nil {
			continue
		}
		h(m.From, m.Payload)
		n.stats.Delivered++
	}
}

// Now returns the network's current tick.
func (n *Network) Now() int64 {
	n.ensureInit()
	return n.clock.Now()
}

// Partition assigns group numbers to nodes (a copy is stored). Nodes not
// listed are in group 0. Only messages whose endpoints share a group at
// delivery time are delivered.
func (n *Network) Partition(groups map[string]int) {
	n.ensureInit()
	cp := make(map[string]int, len(groups))
	for k, v := range groups {
		cp[k] = v
	}
	n.groups = cp
}

// Heal clears all partition groups (everyone in group 0).
func (n *Network) Heal() {
	n.ensureInit()
	n.groups = make(map[string]int)
}

// InSameGroup reports whether a and b are in the same partition group.
// Unlisted nodes are group 0.
func (n *Network) InSameGroup(a, b string) bool {
	return n.groups[a] == n.groups[b]
}

// Stats returns a copy of the network counters.
func (n *Network) Stats() Stats {
	return n.stats
}

// Pending returns the number of queued (not yet delivered/dropped) messages.
func (n *Network) Pending() int {
	return len(n.queue)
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
	rng := rand.New(rand.NewSource(seed))
	s := &Sim{
		Clock: NewClock(),
		rng:   rng,
		seed:  seed,
	}
	s.Network = NewNetwork(rng, 1, 3, 0, 0)
	s.Network.clock = s.Clock
	return s
}

// Tick advances virtual time by one tick: the clock advances and the
// network delivers due messages.
func (s *Sim) Tick() {
	s.Network.Tick()
}

// Run advances the simulation by ticks ticks; ticks <= 0 is a no-op.
func (s *Sim) Run(ticks int) {
	for i := 0; i < ticks; i++ {
		s.Tick()
	}
}

// Now returns the current virtual tick.
func (s *Sim) Now() int64 {
	return s.Clock.Now()
}

// Seed returns the seed the simulation was created with.
func (s *Sim) Seed() int64 {
	return s.seed
}

// RNG returns the simulation's single RNG (also used by its Network).
// Callers must not draw from it outside the simulation, or reproducibility
// of a scenario is lost.
func (s *Sim) RNG() *rand.Rand {
	return s.rng
}

// ---------------------------------------------------------------------------
// CrashableNode: crash-restart injection around a message handler.
// ---------------------------------------------------------------------------

// CrashableNode wraps a handler so messages delivered while Crashed are
// silently dropped. The network still counts such messages as delivered
// (delivery to the endpoint happened); the drop is node-internal.
type CrashableNode struct {
	ID      string
	Crashed bool
	Handler func(from string, payload []byte)
}

// NewCrashableNode creates a node in the running (not crashed) state.
func NewCrashableNode(id string) *CrashableNode {
	return &CrashableNode{ID: id}
}

// WrapHandler returns a handler that drops messages while the node is
// crashed and otherwise forwards to h (which may be nil).
func (n *CrashableNode) WrapHandler(h func(from string, payload []byte)) func(from string, payload []byte) {
	return func(from string, payload []byte) {
		if n.Crashed {
			return
		}
		if h != nil {
			h(from, payload)
		}
	}
}

// Crash marks the node crashed; its handler drops everything.
func (n *CrashableNode) Crash() {
	n.Crashed = true
}

// Restart marks the node running again.
func (n *CrashableNode) Restart() {
	n.Crashed = false
}

// IsCrashed reports whether the node is crashed.
func (n *CrashableNode) IsCrashed() bool {
	return n.Crashed
}

// RegisterCrashable registers node on the network with a handler that reads
// node.Crashed and node.Handler at delivery time, so Handler may be assigned
// before or after registration.
func (n *Network) RegisterCrashable(node *CrashableNode) {
	if node == nil {
		return
	}
	n.Register(node.ID, func(from string, payload []byte) {
		if node.Crashed {
			return
		}
		if node.Handler != nil {
			node.Handler(from, payload)
		}
	})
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
// Wire format: each broadcast payload is "<index>:<entry>" (index is a
// decimal int, entry may itself contain ':'). Followers only accept
// payloads from leaderID, dedupe/replace by index, and buffer out-of-order
// entries until gaps fill, so reordered, duplicated, or replayed broadcasts
// (BroadcastAll) converge idempotently.
type LogCluster struct {
	// DropFirstBroadcast is a planted-bug knob: when true, the next Append
	// still appends locally on the leader but silently skips its broadcast
	// (once, clearing the flag) — simulating a lost-broadcast bug.
	// BroadcastAll is unaffected.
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
	return []byte(fmt.Sprintf("%d:%s", idx, entry))
}

func decodeEntry(payload []byte) (int, string, bool) {
	s := string(payload)
	i := strings.IndexByte(s, ':')
	if i < 0 {
		return 0, "", false
	}
	idx, err := strconv.Atoi(s[:i])
	if err != nil || idx < 0 {
		return 0, "", false
	}
	return idx, s[i+1:], true
}

// onAppend applies one replication payload to nodeID, ignoring anything not
// sent by the leader or not in wire format.
func (c *LogCluster) onAppend(nodeID, from string, payload []byte) {
	if from != c.leaderID {
		return
	}
	idx, entry, ok := decodeEntry(payload)
	if !ok {
		return
	}
	c.applyEntry(nodeID, idx, entry)
}

// applyEntry inserts entry at idx, buffering it if earlier indexes are still
// missing, then drains any now-consecutive buffered entries.
func (c *LogCluster) applyEntry(nodeID string, idx int, entry string) {
	node := c.nodes[nodeID]
	if node == nil {
		return
	}
	if idx < len(node.Log) {
		node.Log[idx] = entry // already have this index: dedupe / heal in place
		return
	}
	if idx > len(node.Log) {
		c.pending[nodeID][idx] = entry
		return
	}
	node.Log = append(node.Log, entry)
	for {
		next := len(node.Log)
		e, ok := c.pending[nodeID][next]
		if !ok {
			return
		}
		delete(c.pending[nodeID], next)
		node.Log = append(node.Log, e)
	}
}

// Append appends entry to the leader's log and broadcasts it to every other
// node (in cluster order). If DropFirstBroadcast is set, the broadcast is
// skipped once and the flag cleared (planted bug). A missing leader node
// makes Append a no-op.
func (c *LogCluster) Append(entry string) {
	leader := c.nodes[c.leaderID]
	if leader == nil {
		return
	}
	idx := len(leader.Log)
	leader.Log = append(leader.Log, entry)

	if c.DropFirstBroadcast {
		c.DropFirstBroadcast = false
		return
	}
	payload := encodeEntry(idx, entry)
	for _, id := range c.order {
		if id == c.leaderID {
			continue
		}
		c.sim.Network.Send(c.leaderID, id, payload)
	}
}

// BroadcastAll re-sends the leader's entire log, in index order, to every
// other node. It is the heal/convergence path after partitions or dropped
// broadcasts and is unaffected by DropFirstBroadcast.
func (c *LogCluster) BroadcastAll() {
	leader := c.nodes[c.leaderID]
	if leader == nil {
		return
	}
	for idx, entry := range leader.Log {
		payload := encodeEntry(idx, entry)
		for _, id := range c.order {
			if id == c.leaderID {
				continue
			}
			c.sim.Network.Send(c.leaderID, id, payload)
		}
	}
}

// Node returns the LogNode for id, or nil if unknown.
func (c *LogCluster) Node(id string) *LogNode {
	return c.nodes[id]
}

// LogsEqual reports whether every node's log is identical (nil and empty
// logs compare equal).
func (c *LogCluster) LogsEqual() bool {
	for i := 1; i < len(c.order); i++ {
		if !equalStringSlices(c.nodes[c.order[0]].Log, c.nodes[c.order[i]].Log) {
			return false
		}
	}
	return true
}

func equalStringSlices(a, b []string) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}
