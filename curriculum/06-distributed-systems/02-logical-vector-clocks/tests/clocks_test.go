package logicalclocks

import (
	"fmt"
	"sync"
	"testing"
)

func TestLamportClockOrderingAndConcurrency(t *testing.T) {
	a := NewLamportClock()
	b := NewLamportClock()

	if a.Time() != 0 || b.Time() != 0 {
		t.Fatalf("expected initial clocks at 0, got %d and %d", a.Time(), b.Time())
	}

	t1 := a.Tick() // A local event -> 1
	t2 := a.Tick() // A sends msg -> 2
	if t1 != 1 || t2 != 2 {
		t.Fatalf("expected ticks 1, 2; got %d, %d", t1, t2)
	}

	// B is ahead locally (5), receives t2=2 -> max(5, 2) + 1 = 6
	for i := 0; i < 5; i++ {
		b.Tick()
	}
	tb := b.Update(t2)
	if tb != 6 {
		t.Fatalf("expected Update(2) on clock=5 to return 6, got %d", tb)
	}

	// A receives tb=6 when at 2 -> max(2, 6) + 1 = 7
	ta := a.Update(tb)
	if ta != 7 || ta <= tb {
		t.Fatalf("expected causal receive on A to be 7 (> %d), got %d", tb, ta)
	}

	// Concurrent safety under parallel ticks/updates
	c := NewLamportClock()
	var wg sync.WaitGroup
	for g := 0; g < 8; g++ {
		wg.Add(1)
		go func(id int) {
			defer wg.Done()
			for i := 0; i < 100; i++ {
				if i%2 == 0 {
					c.Tick()
				} else {
					c.Update(uint64(id + i))
				}
			}
		}(g)
	}
	wg.Wait()
	if c.Time() < 800 {
		t.Fatalf("expected monotonic advances >= 800, got %d", c.Time())
	}
}

func TestVectorClockComparisonAndZeroSemantics(t *testing.T) {
	a := NewVectorClock()
	b := NewVectorClock()

	if a.Compare(b) != Equal {
		t.Fatalf("two empty vector clocks must be Equal, got %v", a.Compare(b))
	}
	if a.Get("missing") != 0 {
		t.Fatalf("expected 0 for absent node, got %d", a.Get("missing"))
	}
	if a.Compare(nil) != Equal || (*VectorClock)(nil).Compare(a) != Equal || (*VectorClock)(nil).Compare(nil) != Equal {
		t.Fatalf("empty/nil vector clocks must compare Equal")
	}
	a.Merge(nil)
	if a.Compare(b) != Equal {
		t.Fatalf("Merge(nil) mutated empty clock")
	}

	a.Increment("n1")
	if a.Compare(nil) != After || (*VectorClock)(nil).Compare(a) != Before {
		t.Fatalf("expected non-empty clock After nil and nil Before non-empty")
	}
	a.Merge(nil)
	if a.Get("n1") != 1 {
		t.Fatalf("Merge(nil) altered clock: got %d", a.Get("n1"))
	}
	if a.Compare(b) != After || b.Compare(a) != Before {
		t.Fatalf("expected a After b and b Before a, got %v / %v", a.Compare(b), b.Compare(a))
	}
	if !b.HappensBefore(a) || a.HappensBefore(b) {
		t.Fatalf("HappensBefore mismatch")
	}

	// Independent increment on n2 makes a and b Concurrent
	b.Increment("n2")
	if a.Compare(b) != Concurrent || b.Compare(a) != Concurrent {
		t.Fatalf("expected Concurrent, got %v / %v", a.Compare(b), b.Compare(a))
	}
	if !a.IsConcurrent(b) {
		t.Fatalf("expected IsConcurrent true")
	}

	// Immutability of Copy and Merge
	cp := a.Copy()
	cp.Merge(b)
	cp.Increment("n1")
	if a.Get("n2") != 0 || a.Get("n1") != 1 {
		t.Fatalf("Copy/Merge mutated original clock: %+v", a)
	}
	if !a.HappensBefore(cp) || !b.HappensBefore(cp) {
		t.Fatalf("merged+incremented clock must happen after both parents")
	}
}

func TestVectorClockThreeNodeMessageTrace(t *testing.T) {
	// Classic causal trace across nodes A, B, C
	vcA := NewVectorClock()
	vcB := NewVectorClock()
	vcC := NewVectorClock()

	// e1 on A
	vcA.Increment("A")
	e1 := vcA.Copy()

	// A sends to B -> e2 on B
	vcB.Merge(e1)
	vcB.Increment("B")
	e2 := vcB.Copy()

	// Independent event e3 on C
	vcC.Increment("C")
	e3 := vcC.Copy()

	// B sends to C -> e4 on C
	vcC.Merge(e2)
	vcC.Increment("C")
	e4 := vcC.Copy()

	if !e1.HappensBefore(e2) {
		t.Fatal("e1 must happen before e2")
	}
	if !e1.HappensBefore(e4) {
		t.Fatal("e1 must happen before e4 transitively")
	}
	if !e2.IsConcurrent(e3) || !e1.IsConcurrent(e3) {
		t.Fatal("e3 must be concurrent with both e1 and e2")
	}
	if !e3.HappensBefore(e4) {
		t.Fatal("e3 must happen before e4")
	}
}

func TestCausalStoreSiblingsAndReconciliation(t *testing.T) {
	store := NewCausalStore()

	// First write: cart = ["book"]
	c1 := store.Put("cart", "book", "node-a", nil)
	c1Snap := c1.Copy()
	// Causal overwrite using c1: cart = ["book,pen"]
	c2 := store.Put("cart", "book,pen", "node-a", c1)
	// Mutating c1 after Put must not corrupt stored clocks
	c1.Increment("mutated-caller")
	if store.Get("cart")[0].Clock.Get("mutated-caller") != 0 {
		t.Fatal("Put did not defensively copy context")
	}

	versions := store.Get("cart")
	if len(versions) != 1 || versions[0].Value != "book,pen" {
		t.Fatalf("expected 1 collapsed version 'book,pen', got %+v", versions)
	}

	// Stale dominated Put (nil context at node-a -> {node-a:1} < c2={node-a:2}) must not break antichain
	store.Put("cart", "stale-overwrite", "node-a", nil)
	versions = store.Get("cart")
	if len(versions) != 1 || versions[0].Value != "book,pen" {
		t.Fatalf("expected stale dominated Put to be ignored (antichain), got %+v", versions)
	}

	// Mutating returned clock must not affect store state
	versions[0].Clock.Increment("rogue")
	if store.Get("cart")[0].Clock.Get("rogue") != 0 {
		t.Fatal("Get returned non-defensive clock reference")
	}

	// Stale concurrent write using c1Snap from another coordinator node-b
	c3 := store.Put("cart", "book,mug", "node-b", c1Snap)
	versions = store.Get("cart")
	if len(versions) != 2 {
		t.Fatalf("expected 2 concurrent siblings, got %d (%+v)", len(versions), versions)
	}
	if !c2.IsConcurrent(c3) {
		t.Fatal("expected c2 and c3 to be concurrent")
	}

	// Stale dominated Put when multiple concurrent siblings exist must also preserve antichain
	store.Put("cart", "stale-with-siblings", "node-a", nil)
	versions = store.Get("cart")
	if len(versions) != 2 {
		t.Fatalf("expected 2 concurrent siblings after stale Put, got %d (%+v)", len(versions), versions)
	}

	// Client reads both siblings, merges contexts, and reconciles
	mergedCtx := versions[0].Clock.Copy()
	mergedCtx.Merge(versions[1].Clock)
	store.Put("cart", "book,pen,mug", "node-a", mergedCtx)

	reconciled := store.Get("cart")
	if len(reconciled) != 1 || reconciled[0].Value != "book,pen,mug" {
		t.Fatalf("expected reconciliation to collapse siblings to 1 version, got %+v", reconciled)
	}
}

func TestCausalStoreMergeReplica(t *testing.T) {
	r1 := NewCausalStore()
	r2 := NewCausalStore()

	base := r1.Put("profile", "v1", "n1", nil)
	r2.MergeReplica("profile", r1.Get("profile"))

	// Partitioned concurrent writes on r1 and r2
	r1.Put("profile", "v2-n1", "n1", base)
	r2.Put("profile", "v2-n2", "n2", base)

	// Sync r2 -> r1: r1 should now hold both concurrent siblings
	r1.MergeReplica("profile", r2.Get("profile"))
	got := r1.Get("profile")
	if len(got) != 2 {
		t.Fatalf("expected 2 siblings after merging concurrent replicas, got %d", len(got))
	}

	// Merging again is idempotent (no duplicate siblings)
	r1.MergeReplica("profile", r2.Get("profile"))
	if len(r1.Get("profile")) != 2 {
		t.Fatalf("expected idempotent MergeReplica, got %d siblings", len(r1.Get("profile")))
	}

	// Reconcile on r1 and replicate back to r2: r2 must prune its stale sibling
	ctx := got[0].Clock.Copy()
	ctx.Merge(got[1].Clock)
	r1.Put("profile", "v3-merged", "n1", ctx)
	r2.MergeReplica("profile", r1.Get("profile"))

	final := r2.Get("profile")
	if len(final) != 1 || final[0].Value != "v3-merged" {
		t.Fatalf("expected r2 to converge to single reconciled value, got %+v", final)
	}

	// MergeReplica must defensively copy remote clocks
	remote := r1.Get("profile")
	r3 := NewCausalStore()
	r3.MergeReplica("profile", remote)
	remote[0].Clock.Increment("tamper")
	if r3.Get("profile")[0].Clock.Get("tamper") != 0 {
		t.Fatal("MergeReplica did not defensively copy remote clocks")
	}
}

func TestCausalStoreConcurrentAccessAndAntichain(t *testing.T) {
	store := NewCausalStore()
	var wg sync.WaitGroup
	for g := 0; g < 8; g++ {
		wg.Add(1)
		go func(id int) {
			defer wg.Done()
			node := fmt.Sprintf("node-%d", id%3)
			var ctx *VectorClock
			for i := 0; i < 40; i++ {
				key := fmt.Sprintf("k-%d", i%4)
				if i%3 == 0 {
					sibs := store.Get(key)
					if len(sibs) > 0 {
						merged := NewVectorClock()
						for _, s := range sibs {
							merged.Merge(s.Clock)
						}
						ctx = merged
					}
				}
				ctx = store.Put(key, fmt.Sprintf("v-%d-%d", id, i), node, ctx)
				if i%5 == 0 {
					store.MergeReplica(key, []VersionedValue{{
						Value: "remote",
						Clock: ctx.Copy(),
					}})
				}
			}
		}(g)
	}
	wg.Wait()

	for k := 0; k < 4; k++ {
		sibs := store.Get(fmt.Sprintf("k-%d", k))
		if len(sibs) == 0 {
			t.Fatalf("expected non-empty siblings for k-%d", k)
		}
		for i := 0; i < len(sibs); i++ {
			for j := i + 1; j < len(sibs); j++ {
				if ord := sibs[i].Clock.Compare(sibs[j].Clock); ord != Concurrent {
					t.Fatalf("antichain violated for k-%d: sib[%d] vs sib[%d] = %v", k, i, j, ord)
				}
			}
		}
	}
}

func BenchmarkVectorClockCompare(b *testing.B) {
	vc1 := NewVectorClock()
	vc2 := NewVectorClock()
	for i := 0; i < 16; i++ {
		node := fmt.Sprintf("node-%d", i)
		for j := 0; j <= i; j++ {
			vc1.Increment(node)
			vc2.Increment(node)
		}
	}
	vc2.Increment("node-7")

	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_ = vc1.Compare(vc2)
	}
}
