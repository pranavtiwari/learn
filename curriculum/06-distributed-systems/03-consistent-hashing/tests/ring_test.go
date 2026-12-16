package consistenthash

import (
	"fmt"
	"sync"
	"testing"
)

func TestEmptyAndBasicRouting(t *testing.T) {
	r := NewRing(50)
	if node, ok := r.GetNode("k1"); ok || node != "" {
		t.Fatalf("expected empty ring lookup to return ('', false), got (%q, %v)", node, ok)
	}
	if nodes := r.GetNodes("k1", 3); len(nodes) != 0 {
		t.Fatalf("expected empty slice for empty ring, got %v", nodes)
	}

	r.RemoveNode("absent") // no-op on empty ring
	r.AddNode("node-a")
	r.AddNode("node-a") // idempotent
	r.RemoveNode("absent") // no-op on non-empty ring
	node, ok := r.GetNode("user:42")
	if !ok || node != "node-a" {
		t.Fatalf("expected ('node-a', true), got (%q, %v)", node, ok)
	}
	if nodes := r.GetNodes("user:42", 0); len(nodes) != 0 {
		t.Fatalf("expected empty slice for GetNodes(count=0), got %v", nodes)
	}
	if nodes := r.GetNodes("user:42", -1); len(nodes) != 0 {
		t.Fatalf("expected empty slice for GetNodes(count=-1), got %v", nodes)
	}

	r.RemoveNode("node-a")
	if _, ok := r.GetNode("user:42"); ok {
		t.Fatalf("expected empty ring after removing only node")
	}

	// NewRing(0) defaults to 100 vnodes and distributes across nodes
	rDef := NewRing(0)
	rDef.AddNode("n1")
	rDef.AddNode("n2")
	if got, ok := rDef.GetNode("some-key"); !ok || (got != "n1" && got != "n2") {
		t.Fatalf("NewRing(0) failed lookup: (%q, %v)", got, ok)
	}
}

func TestMinimalKeyMovementOnNodeAddAndRemove(t *testing.T) {
	r := NewRing(150)
	initialNodes := []string{"node-1", "node-2", "node-3", "node-4", "node-5"}
	for _, n := range initialNodes {
		r.AddNode(n)
	}

	const totalKeys = 10000
	before := make([]string, totalKeys)
	for i := 0; i < totalKeys; i++ {
		n, ok := r.GetNode(fmt.Sprintf("key-%d", i))
		if !ok {
			t.Fatal("unexpected empty ring")
		}
		before[i] = n
	}

	// Add 6th node: ideal movement is ~1/6 (16.7%). Modulo hashing would move ~83%!
	// Strict monotonicity: any key that moves MUST move exclusively to "node-6".
	r.AddNode("node-6")
	moved := 0
	for i := 0; i < totalKeys; i++ {
		after, _ := r.GetNode(fmt.Sprintf("key-%d", i))
		if after != before[i] {
			if after != "node-6" {
				t.Fatalf("monotonicity violated for key-%d: moved from %q to %q (want 'node-6')", i, before[i], after)
			}
			moved++
		}
	}
	moveRatio := float64(moved) / float64(totalKeys)
	if moveRatio > 0.28 || moveRatio < 0.08 {
		t.Fatalf("expected key movement ratio near 16.7%% (8%%-28%%), got %.2f%%", moveRatio*100)
	}

	// Remove node-6: every key must map back to its exact original owner!
	r.RemoveNode("node-6")
	for i := 0; i < totalKeys; i++ {
		restored, _ := r.GetNode(fmt.Sprintf("key-%d", i))
		if restored != before[i] {
			t.Fatalf("key-%d mapped to %q after removing node-6, want %q", i, restored, before[i])
		}
	}
}

func TestLoadBalanceDistributionWithVnodes(t *testing.T) {
	r := NewRing(150)
	nodes := []string{"s1", "s2", "s3", "s4"}
	for _, n := range nodes {
		r.AddNode(n)
	}

	counts := make(map[string]int)
	const totalKeys = 20000
	for i := 0; i < totalKeys; i++ {
		n, _ := r.GetNode(fmt.Sprintf("obj:%d", i))
		counts[n]++
	}

	// Ideal per node is 25% (5000). With 150 vnodes, each should be comfortably in [18%, 32%].
	for _, n := range nodes {
		share := float64(counts[n]) / float64(totalKeys)
		if share < 0.18 || share > 0.32 {
			t.Fatalf("node %s received %.2f%% of keys (expected 18%%-32%%)", n, share*100)
		}
	}
}

func TestReplicationPreferenceListDistinctNodes(t *testing.T) {
	r := NewRing(100)
	r.AddNode("dc1-a")
	r.AddNode("dc1-b")
	r.AddNode("dc1-c")
	r.AddNode("dc1-d")

	for i := 0; i < 100; i++ {
		key := fmt.Sprintf("replica-key-%d", i)
		primary, _ := r.GetNode(key)
		prefs := r.GetNodes(key, 3)

		if len(prefs) != 3 {
			t.Fatalf("expected 3 preference nodes, got %d (%v)", len(prefs), prefs)
		}
		if prefs[0] != primary {
			t.Fatalf("expected primary %q first in preference list, got %v", primary, prefs)
		}

		seen := make(map[string]bool)
		for _, p := range prefs {
			if seen[p] {
				t.Fatalf("duplicate physical node %q in preference list %v", p, prefs)
			}
			seen[p] = true
		}
	}

	// Requesting more replicas than physical nodes should return all physical nodes
	all := r.GetNodes("any-key", 10)
	if len(all) != 4 {
		t.Fatalf("expected 4 distinct physical nodes when requesting 10, got %d", len(all))
	}
}

func TestConcurrentRingOperations(t *testing.T) {
	r := NewRing(64)
	r.AddNode("base-1")
	r.AddNode("base-2")
	r.AddNode("base-3")

	var wg sync.WaitGroup
	for g := 0; g < 6; g++ {
		wg.Add(1)
		go func(id int) {
			defer wg.Done()
			for i := 0; i < 100; i++ {
				key := fmt.Sprintf("concurrent-key-%d-%d", id, i)
				if node, ok := r.GetNode(key); !ok || node == "" {
					t.Errorf("unexpected empty GetNode during concurrent ops")
					return
				}
				if prefs := r.GetNodes(key, 2); len(prefs) < 2 {
					t.Errorf("expected at least 2 preference nodes, got %v", prefs)
					return
				}
			}
		}(g)
	}
	for w := 0; w < 2; w++ {
		wg.Add(1)
		go func(id int) {
			defer wg.Done()
			dyn := fmt.Sprintf("dyn-%d", id)
			for i := 0; i < 20; i++ {
				r.AddNode(dyn)
				r.RemoveNode(dyn)
			}
		}(w)
	}
	wg.Wait()
}

func BenchmarkGetNode(b *testing.B) {
	r := NewRing(150)
	for i := 0; i < 10; i++ {
		r.AddNode(fmt.Sprintf("node-%d", i))
	}
	keys := make([]string, 1024)
	for i := range keys {
		keys[i] = fmt.Sprintf("bench-key-%d", i)
	}

	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_, _ = r.GetNode(keys[i&1023])
	}
}
