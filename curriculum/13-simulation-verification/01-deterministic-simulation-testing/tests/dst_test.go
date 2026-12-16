package dst

import (
	"fmt"
	"reflect"
	"testing"
)

// newExactSim returns a Sim whose network delivers after exactly latency
// ticks with no drops or duplicates.
func newExactSim(seed int64, latency int64) *Sim {
	sim := NewSim(seed)
	sim.Network.MinLatency = latency
	sim.Network.MaxLatency = latency
	sim.Network.DropProb = 0
	sim.Network.DupProb = 0
	return sim
}

func mustNodeLog(t *testing.T, c *LogCluster, id string) []string {
	t.Helper()
	n := c.Node(id)
	if n == nil {
		t.Fatalf("Node(%q) = nil, want a LogNode", id)
	}
	return n.Log
}

// runSeededScenario sends 10 messages under drop/dup/latency jitter and
// returns the delivered payloads in delivery order plus final stats.
func runSeededScenario(t *testing.T, seed int64) ([]string, Stats) {
	t.Helper()
	sim := NewSim(seed)
	sim.Network.MinLatency = 1
	sim.Network.MaxLatency = 3
	sim.Network.DropProb = 0.3
	sim.Network.DupProb = 0.2
	var got []string
	sim.Network.Register("a", func(from string, payload []byte) {})
	sim.Network.Register("b", func(from string, payload []byte) {
		got = append(got, string(payload))
	})
	for i := 0; i < 10; i++ {
		sim.Network.Send("a", "b", []byte(fmt.Sprintf("m%d", i)))
	}
	sim.Run(20)
	return got, sim.Network.Stats()
}

func TestClockMonotonic(t *testing.T) {
	c := NewClock()
	if c.Now() != 0 {
		t.Fatalf("new clock Now() = %d, want 0", c.Now())
	}
	c.Advance(5)
	if c.Now() != 5 {
		t.Fatalf("after Advance(5) Now() = %d, want 5", c.Now())
	}
	c.Advance(-3) // negative delta treated as 0
	if c.Now() != 5 {
		t.Fatalf("after Advance(-3) Now() = %d, want 5 (no-op)", c.Now())
	}
	c.Set(3) // backward: no-op
	if c.Now() != 5 {
		t.Fatalf("after Set(3) Now() = %d, want 5 (forward-only)", c.Now())
	}
	c.Set(9)
	if c.Now() != 9 {
		t.Fatalf("after Set(9) Now() = %d, want 9", c.Now())
	}
}

func TestDeterministicDeliverySameSeed(t *testing.T) {
	got1, stats1 := runSeededScenario(t, 42)
	got2, stats2 := runSeededScenario(t, 42)
	if !reflect.DeepEqual(got1, got2) {
		t.Fatalf("same seed diverged:\nrun1=%v\nrun2=%v", got1, got2)
	}
	if stats1 != stats2 {
		t.Fatalf("same seed stats diverged: %+v vs %+v", stats1, stats2)
	}
	if stats1.Sent != 10 {
		t.Fatalf("Stats.Sent = %d, want 10", stats1.Sent)
	}
	if got1 == nil {
		t.Fatalf("expected some deliveries under seed 42 scenario, got none (stats=%+v)", stats1)
	}
}

func TestDropAllMessages(t *testing.T) {
	sim := NewSim(7)
	sim.Network.DropProb = 1
	sim.Network.DupProb = 0
	var got []string
	sim.Network.Register("b", func(from string, payload []byte) { got = append(got, string(payload)) })
	for i := 0; i < 5; i++ {
		sim.Network.Send("a", "b", []byte("x"))
	}
	sim.Run(10)
	st := sim.Network.Stats()
	if st.Sent != 5 || st.Dropped != 5 || st.Delivered != 0 {
		t.Fatalf("stats = %+v, want Sent=5 Dropped=5 Delivered=0", st)
	}
	if len(got) != 0 {
		t.Fatalf("handler received %v, want nothing", got)
	}
	if sim.Network.Pending() != 0 {
		t.Fatalf("Pending() = %d, want 0", sim.Network.Pending())
	}
}

func TestExactLatency(t *testing.T) {
	sim := newExactSim(1, 5)
	var got []string
	sim.Network.Register("b", func(from string, payload []byte) { got = append(got, string(payload)) })
	sim.Network.Send("a", "b", []byte("hello"))
	sim.Run(4)
	if len(got) != 0 {
		t.Fatalf("after 4 ticks received %v, want nothing (latency 5)", got)
	}
	sim.Tick() // 5th tick
	if len(got) != 1 || got[0] != "hello" {
		t.Fatalf("after 5 ticks received %v, want [hello]", got)
	}
	if sim.Now() != 5 {
		t.Fatalf("sim.Now() = %d, want 5", sim.Now())
	}
}

func TestPartitionDropAndHeal(t *testing.T) {
	sim := newExactSim(3, 1)
	var gotAB, gotAA []string
	sim.Network.Register("a", func(from string, payload []byte) { gotAA = append(gotAA, string(payload)) })
	sim.Network.Register("b", func(from string, payload []byte) { gotAB = append(gotAB, string(payload)) })

	sim.Network.Partition(map[string]int{"a": 1, "b": 2})
	if sim.Network.InSameGroup("a", "b") {
		t.Fatalf("InSameGroup(a,b) = true under partition, want false")
	}
	if !sim.Network.InSameGroup("a", "a") {
		t.Fatalf("InSameGroup(a,a) = false, want true")
	}
	if sim.Network.InSameGroup("a", "unlisted") {
		// a is group 1; unlisted nodes default to group 0.
		t.Fatalf("InSameGroup(a,unlisted) = true, want false (unlisted = group 0)")
	}

	sim.Network.Send("a", "b", []byte("cross"))
	sim.Network.Send("a", "a", []byte("local"))
	sim.Run(5)
	if len(gotAB) != 0 {
		t.Fatalf("cross-partition delivery happened: %v", gotAB)
	}
	if len(gotAA) != 1 || gotAA[0] != "local" {
		t.Fatalf("same-group delivery = %v, want [local]", gotAA)
	}
	if st := sim.Network.Stats(); st.PartitionDropped != 1 {
		t.Fatalf("PartitionDropped = %d, want 1 (stats=%+v)", st.PartitionDropped, st)
	}

	sim.Network.Heal()
	if !sim.Network.InSameGroup("a", "b") {
		t.Fatalf("InSameGroup(a,b) = false after Heal, want true")
	}
	sim.Network.Send("a", "b", []byte("after-heal"))
	sim.Run(5)
	if len(gotAB) != 1 || gotAB[0] != "after-heal" {
		t.Fatalf("post-heal delivery = %v, want [after-heal]", gotAB)
	}
}

func TestDuplicateDelivery(t *testing.T) {
	sim := newExactSim(11, 1)
	sim.Network.DupProb = 1
	var got []string
	sim.Network.Register("b", func(from string, payload []byte) { got = append(got, string(payload)) })
	for _, m := range []string{"m1", "m2", "m3"} {
		sim.Network.Send("a", "b", []byte(m))
	}
	sim.Run(5)
	want := []string{"m1", "m1", "m2", "m2", "m3", "m3"}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("received %v, want %v (each message twice)", got, want)
	}
	st := sim.Network.Stats()
	if st.Duplicated != 3 || st.Delivered != 6 || st.Sent != 3 {
		t.Fatalf("stats = %+v, want Sent=3 Duplicated=3 Delivered=6", st)
	}
}

func TestCrashableNode(t *testing.T) {
	sim := newExactSim(5, 1)
	node := NewCrashableNode("b")
	var got []string
	node.Handler = func(from string, payload []byte) { got = append(got, string(payload)) }
	sim.Network.RegisterCrashable(node)

	sim.Network.Send("a", "b", []byte("before"))
	sim.Run(3)
	if len(got) != 1 {
		t.Fatalf("running node received %v, want [before]", got)
	}

	node.Crash()
	if !node.IsCrashed() {
		t.Fatalf("IsCrashed() = false after Crash()")
	}
	sim.Network.Send("a", "b", []byte("while-crashed"))
	sim.Run(3)
	if len(got) != 1 {
		t.Fatalf("crashed node received messages: %v, want only [before]", got)
	}

	node.Restart()
	if node.IsCrashed() {
		t.Fatalf("IsCrashed() = true after Restart()")
	}
	sim.Network.Send("a", "b", []byte("after-restart"))
	sim.Run(3)
	want := []string{"before", "after-restart"}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("received %v, want %v", got, want)
	}
}

func TestWrapHandlerDropsWhenCrashed(t *testing.T) {
	node := NewCrashableNode("b")
	var got []string
	h := node.WrapHandler(func(from string, payload []byte) { got = append(got, string(payload)) })
	h("a", []byte("live"))
	node.Crash()
	h("a", []byte("dead"))
	if !reflect.DeepEqual(got, []string{"live"}) {
		t.Fatalf("wrapped handler saw %v, want [live]", got)
	}
}

func TestNoHandlerNotDelivered(t *testing.T) {
	sim := newExactSim(9, 1)
	sim.Network.Send("a", "ghost", []byte("x"))
	sim.Run(5)
	st := sim.Network.Stats()
	if st.Delivered != 0 {
		t.Fatalf("Delivered = %d, want 0 for unregistered node (stats=%+v)", st.Delivered, st)
	}
	if sim.Network.Pending() != 0 {
		t.Fatalf("Pending() = %d, want 0 after due tick", sim.Network.Pending())
	}
}

func TestSendDuringDeliveryWaitsNextTick(t *testing.T) {
	sim := newExactSim(13, 0) // zero latency: reply would be due same tick
	var gotA, gotB []string
	sim.Network.Register("b", func(from string, payload []byte) {
		gotB = append(gotB, string(payload))
		sim.Network.Send("b", "a", []byte("reply"))
	})
	sim.Network.Register("a", func(from string, payload []byte) { gotA = append(gotA, string(payload)) })

	sim.Network.Send("a", "b", []byte("ping"))
	sim.Tick()
	if len(gotB) != 1 {
		t.Fatalf("after tick 1 b received %v, want [ping]", gotB)
	}
	if len(gotA) != 0 {
		t.Fatalf("reply delivered in same tick (snapshot violated): %v", gotA)
	}
	sim.Tick()
	if !reflect.DeepEqual(gotA, []string{"reply"}) {
		t.Fatalf("after tick 2 a received %v, want [reply]", gotA)
	}
}

func TestSimRunAndSeed(t *testing.T) {
	sim := NewSim(99)
	if sim.Seed() != 99 {
		t.Fatalf("Seed() = %d, want 99", sim.Seed())
	}
	if sim.RNG() == nil {
		t.Fatalf("RNG() = nil, want the simulation RNG")
	}
	sim.Run(0)
	sim.Run(-2)
	if sim.Now() != 0 {
		t.Fatalf("Now() = %d after Run(0)/Run(-2), want 0", sim.Now())
	}
	sim.Run(3)
	if sim.Now() != 3 {
		t.Fatalf("Now() = %d after Run(3), want 3", sim.Now())
	}
}

func TestNetworkStandaloneTickAndNilRNG(t *testing.T) {
	run := func() []string {
		n := NewNetwork(nil, 1, 1, 0, 0)
		var got []string
		n.Register("b", func(from string, payload []byte) { got = append(got, string(payload)) })
		n.Send("a", "b", []byte("solo"))
		n.Tick()
		return got
	}
	a, b := run(), run()
	if !reflect.DeepEqual(a, []string{"solo"}) || !reflect.DeepEqual(a, b) {
		t.Fatalf("standalone nil-rng network runs = %v / %v, want both [solo]", a, b)
	}
}

func TestPendingCountsQueued(t *testing.T) {
	sim := newExactSim(21, 5)
	sim.Network.Register("b", func(from string, payload []byte) {})
	sim.Network.Send("a", "b", []byte("x"))
	sim.Network.Send("a", "b", []byte("y"))
	if sim.Network.Pending() != 2 {
		t.Fatalf("Pending() = %d, want 2", sim.Network.Pending())
	}
	sim.Run(5)
	if sim.Network.Pending() != 0 {
		t.Fatalf("Pending() = %d after delivery, want 0", sim.Network.Pending())
	}
}

func TestLogClusterConverges(t *testing.T) {
	sim := newExactSim(2, 1)
	c := NewLogCluster(sim, []string{"n1", "n2", "n3"}, "n1")
	c.Append("x")
	c.Append("y")
	c.Append("z")
	sim.Run(10)
	if !c.LogsEqual() {
		t.Fatalf("logs diverged: n1=%v n2=%v n3=%v",
			mustNodeLog(t, c, "n1"), mustNodeLog(t, c, "n2"), mustNodeLog(t, c, "n3"))
	}
	for _, id := range []string{"n1", "n2", "n3"} {
		if got, want := mustNodeLog(t, c, id), []string{"x", "y", "z"}; !reflect.DeepEqual(got, want) {
			t.Fatalf("Node(%q).Log = %v, want %v", id, got, want)
		}
	}
	if c.Node("missing") != nil {
		t.Fatalf("Node(missing) != nil, want nil")
	}
}

func TestLogClusterConvergesUnderJitter(t *testing.T) {
	// Default Sim latency (1..3, reordering possible) must still converge:
	// followers buffer by index.
	sim := NewSim(1234)
	c := NewLogCluster(sim, []string{"n1", "n2", "n3"}, "n1")
	for _, e := range []string{"a", "b", "c", "d", "e"} {
		c.Append(e)
	}
	sim.Run(30)
	if !c.LogsEqual() {
		t.Fatalf("logs diverged under jitter: n1=%v n2=%v n3=%v",
			mustNodeLog(t, c, "n1"), mustNodeLog(t, c, "n2"), mustNodeLog(t, c, "n3"))
	}
	if got, want := mustNodeLog(t, c, "n3"), []string{"a", "b", "c", "d", "e"}; !reflect.DeepEqual(got, want) {
		t.Fatalf("follower log = %v, want %v", got, want)
	}
}

func TestLogClusterPartitionHealBroadcast(t *testing.T) {
	sim := newExactSim(4, 1)
	c := NewLogCluster(sim, []string{"n1", "n2", "n3"}, "n1")
	c.Append("a")
	sim.Run(5)
	if !c.LogsEqual() {
		t.Fatalf("pre-partition logs diverged")
	}

	sim.Network.Partition(map[string]int{"n1": 1, "n2": 2, "n3": 2})
	c.Append("b")
	sim.Run(10)
	if c.LogsEqual() {
		t.Fatalf("logs equal under partition, want divergence (leader=%v)", mustNodeLog(t, c, "n1"))
	}
	if got, want := mustNodeLog(t, c, "n1"), []string{"a", "b"}; !reflect.DeepEqual(got, want) {
		t.Fatalf("leader log = %v, want %v", got, want)
	}

	sim.Network.Heal()
	c.BroadcastAll()
	sim.Run(10)
	if !c.LogsEqual() {
		t.Fatalf("logs did not converge after heal+broadcast: n1=%v n2=%v n3=%v",
			mustNodeLog(t, c, "n1"), mustNodeLog(t, c, "n2"), mustNodeLog(t, c, "n3"))
	}
	if got, want := mustNodeLog(t, c, "n2"), []string{"a", "b"}; !reflect.DeepEqual(got, want) {
		t.Fatalf("healed follower log = %v, want %v", got, want)
	}
}

func TestPlantedBugDropFirstBroadcast(t *testing.T) {
	sim := newExactSim(6, 1)
	c := NewLogCluster(sim, []string{"n1", "n2", "n3"}, "n1")

	c.DropFirstBroadcast = true
	c.Append("x")
	sim.Run(10)
	if c.LogsEqual() {
		t.Fatalf("planted bug went undetected: all logs equal %v", mustNodeLog(t, c, "n1"))
	}
	if c.DropFirstBroadcast {
		t.Fatalf("DropFirstBroadcast still true after firing once, want auto-cleared")
	}
	if got, want := mustNodeLog(t, c, "n1"), []string{"x"}; !reflect.DeepEqual(got, want) {
		t.Fatalf("leader log = %v, want %v", got, want)
	}
	if got := mustNodeLog(t, c, "n2"); len(got) != 0 {
		t.Fatalf("follower log = %v, want empty (broadcast dropped)", got)
	}

	// The fix/verification path: replay the leader log after the bug.
	c.BroadcastAll()
	sim.Run(10)
	if !c.LogsEqual() {
		t.Fatalf("logs did not converge after BroadcastAll: n1=%v n2=%v",
			mustNodeLog(t, c, "n1"), mustNodeLog(t, c, "n2"))
	}
}

// runClusterScenario exercises appends, a drop/dup jitter network, a
// partition and a heal+broadcast, returning every node's log and stats.
func runClusterScenario(seed int64) ([][]string, Stats) {
	sim := NewSim(seed)
	sim.Network.MinLatency = 1
	sim.Network.MaxLatency = 3
	sim.Network.DropProb = 0.1
	sim.Network.DupProb = 0.1
	c := NewLogCluster(sim, []string{"n1", "n2", "n3"}, "n1")
	c.Append("a")
	c.Append("b")
	sim.Run(5)
	sim.Network.Partition(map[string]int{"n1": 1, "n2": 2, "n3": 2})
	c.Append("c")
	sim.Run(5)
	sim.Network.Heal()
	c.BroadcastAll()
	sim.Run(15)
	logOf := func(id string) []string {
		if n := c.Node(id); n != nil {
			return n.Log
		}
		return nil
	}
	return [][]string{logOf("n1"), logOf("n2"), logOf("n3")}, sim.Network.Stats()
}

func TestSeedReproducibilityEndToEnd(t *testing.T) {
	logs1, stats1 := runClusterScenario(7)
	logs2, stats2 := runClusterScenario(7)
	if !reflect.DeepEqual(logs1, logs2) {
		t.Fatalf("same-seed cluster scenarios diverged:\nrun1=%v\nrun2=%v", logs1, logs2)
	}
	if stats1 != stats2 {
		t.Fatalf("same-seed stats diverged: %+v vs %+v", stats1, stats2)
	}
	// Leader always holds the full log regardless of network faults.
	if want := []string{"a", "b", "c"}; !reflect.DeepEqual(logs1[0], want) {
		t.Fatalf("leader log = %v, want %v", logs1[0], want)
	}
	if stats1.Sent == 0 {
		t.Fatalf("scenario sent nothing (stats=%+v)", stats1)
	}
}

func TestDuplicatePayloadIsolation(t *testing.T) {
	sim := newExactSim(17, 1)
	sim.Network.DupProb = 1
	var seen []string
	sim.Network.Register("b", func(from string, payload []byte) {
		seen = append(seen, string(payload))
		payload[0] = 'X' // mutate slice in handler; duplicate copy must remain intact
	})
	sim.Network.Send("a", "b", []byte("hello"))
	sim.Run(3)
	if len(seen) != 2 || seen[0] != "hello" || seen[1] != "hello" {
		t.Fatalf("duplicate payload aliased first delivery: seen=%v", seen)
	}
}

func TestSimAndNetworkShareClock(t *testing.T) {
	sim := NewSim(5)
	sim.Clock.Advance(10)
	if sim.Network.Now() != 10 {
		t.Fatalf("Sim.Clock and Network.Now desynced: clock=%d net=%d", sim.Clock.Now(), sim.Network.Now())
	}
	sim.Network.Tick()
	if sim.Now() != 11 {
		t.Fatalf("Network.Tick did not advance Sim.Now: clock=%d net=%d", sim.Now(), sim.Network.Now())
	}
}

func TestMultiSeedSweepDeterminism(t *testing.T) {
	for seed := int64(1); seed <= 25; seed++ {
		logsA, statsA := runClusterScenario(seed)
		logsB, statsB := runClusterScenario(seed)
		if !reflect.DeepEqual(logsA, logsB) || statsA != statsB {
			t.Fatalf("seed %d was not deterministic", seed)
		}

		// After healing drops and replaying leader log, all nodes must converge identically.
		sim := NewSim(seed)
		sim.Network.DropProb = 0.2
		sim.Network.DupProb = 0.2
		c := NewLogCluster(sim, []string{"n1", "n2", "n3"}, "n1")
		c.Append("a")
		c.Append("b")
		c.Append("c")
		sim.Run(10)
		sim.Network.DropProb = 0
		c.BroadcastAll()
		sim.Run(15)
		for i, id := range []string{"n1", "n2", "n3"} {
			got := mustNodeLog(t, c, id)
			if want := []string{"a", "b", "c"}; !reflect.DeepEqual(got, want) {
				t.Fatalf("seed %d node %d failed to converge after heal: %v", seed, i, got)
			}
		}
	}
}

func BenchmarkSimTicks(b *testing.B) {
	sim := NewSim(42)
	sim.Network.Register("b", func(from string, payload []byte) {})
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		sim.Tick()
	}
}

func BenchmarkMessageThroughput(b *testing.B) {
	sim := NewSim(42)
	sim.Network.Register("b", func(from string, payload []byte) {})
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		sim.Network.Send("a", "b", []byte("payload"))
		sim.Run(3)
	}
}
