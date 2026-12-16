package quorums

import (
	"errors"
	"fmt"
	"sync"
	"testing"
)

func TestStrictQuorumReadRepairAndUnavailable(t *testing.T) {
	c, err := NewCluster(ClusterConfig{
		Nodes:        []string{"n1", "n2", "n3", "n4", "n5"},
		N:            3,
		R:            2,
		W:            2,
		SloppyQuorum: false,
	})
	if err != nil {
		t.Fatalf("NewCluster failed: %v", err)
	}

	if err := c.Put("cart:1", []byte("v1")); err != nil {
		t.Fatal(err)
	}

	// Bring down 1 node from preference list (still >= W=2 healthy)
	var downNode string
	for _, n := range []string{"n1", "n2", "n3", "n4", "n5"} {
		if _, ok := c.DirectRead(n, "cart:1"); ok {
			downNode = n
			break
		}
	}
	c.SetNodeHealth(downNode, false)

	// Write v2 succeeds on the remaining 2 preference nodes
	if err := c.Put("cart:1", []byte("v2")); err != nil {
		t.Fatalf("Put(v2) with 2/3 up should succeed: %v", err)
	}

	// Recover downNode (still holds stale v1!), and bring down another replica
	c.SetNodeHealth(downNode, true)
	var otherReplica string
	for _, n := range []string{"n1", "n2", "n3", "n4", "n5"} {
		if n == downNode {
			continue
		}
		if vv, ok := c.DirectRead(n, "cart:1"); ok && string(vv.Value) == "v2" {
			otherReplica = n
			break
		}
	}
	c.SetNodeHealth(otherReplica, false)

	// R=2 overlaps with the remaining up v2 replica -> Get returns v2 AND read-repairs downNode!
	got, err := c.Get("cart:1")
	if err != nil || string(got.Value) != "v2" {
		t.Fatalf("Get(cart:1) = %q, %v; want v2", got.Value, err)
	}
	repaired, ok := c.DirectRead(downNode, "cart:1")
	if !ok || string(repaired.Value) != "v2" {
		t.Fatalf("expected read repair to update %s to v2, got %q (%v)", downNode, repaired.Value, ok)
	}

	// Taking 2 of 3 preference replicas down violates R=2 / W=2 in strict mode
	c.SetNodeHealth(downNode, false)
	if err := c.Put("cart:1", []byte("v3")); !errors.Is(err, ErrQuorumUnavailable) {
		t.Fatalf("expected ErrQuorumUnavailable on Put with < W nodes, got %v", err)
	}
	if _, err := c.Get("cart:1"); !errors.Is(err, ErrQuorumUnavailable) {
		t.Fatalf("expected ErrQuorumUnavailable on Get with < R nodes, got %v", err)
	}
}

func TestSloppyQuorumHintedHandoffAndAntiEntropy(t *testing.T) {
	c, err := NewCluster(ClusterConfig{
		Nodes:        []string{"n1", "n2", "n3", "n4", "n5"},
		N:            3,
		R:            2,
		W:            2,
		SloppyQuorum: true,
	})
	if err != nil {
		t.Fatal(err)
	}

	// Write initial key to discover its 3 preference nodes
	if err := c.Put("session:abc", []byte("init")); err != nil {
		t.Fatal(err)
	}
	var pref []string
	for _, n := range []string{"n1", "n2", "n3", "n4", "n5"} {
		if _, ok := c.DirectRead(n, "session:abc"); ok {
			pref = append(pref, n)
		}
	}
	if len(pref) != 3 {
		t.Fatalf("expected 3 replicas, got %d", len(pref))
	}

	// Take 2 preference nodes down; SloppyQuorum spills hints onto n4/n5 equivalents!
	c.SetNodeHealth(pref[0], false)
	c.SetNodeHealth(pref[1], false)
	if err := c.Put("session:abc", []byte("after-partition")); err != nil {
		t.Fatalf("SloppyQuorum Put should succeed via fallback hints: %v", err)
	}

	// Recover both owners and flush hints
	c.SetNodeHealth(pref[0], true)
	c.SetNodeHealth(pref[1], true)
	delivered := c.FlushHints()
	if delivered < 2 {
		t.Fatalf("expected >= 2 hinted writes delivered, got %d", delivered)
	}
	for _, owner := range pref {
		vv, ok := c.DirectRead(owner, "session:abc")
		if !ok || string(vv.Value) != "after-partition" {
			t.Fatalf("owner %s missing hinted handoff value: %+v (%v)", owner, vv, ok)
		}
	}

	// Test AntiEntropySync across two replicas that silently missed cold writes.
	// Find 2 keys whose preference lists include BOTH pref[0] and pref[2], plus 1 key
	// owned by pref[0] that is NOT owned by pref[2] (to verify scoping).
	var sharedKeys []string
	var unsharedKey string
	for i := 0; i < 200 && (len(sharedKeys) < 2 || unsharedKey == ""); i++ {
		cand := fmt.Sprintf("probe:%d", i)
		if err := c.Put(cand, []byte("seed")); err != nil {
			t.Fatal(err)
		}
		_, has0 := c.DirectRead(pref[0], cand)
		_, has2 := c.DirectRead(pref[2], cand)
		if has0 && has2 && len(sharedKeys) < 2 {
			sharedKeys = append(sharedKeys, cand)
		} else if has0 && !has2 && unsharedKey == "" {
			unsharedKey = cand
		}
	}
	if len(sharedKeys) < 2 || unsharedKey == "" {
		t.Fatalf("failed to find shared/unshared keys: shared=%v unshared=%q", sharedKeys, unsharedKey)
	}

	// Already in sync -> AntiEntropySync must return 0
	if repaired := c.AntiEntropySync(pref[0], pref[2]); repaired != 0 {
		t.Fatalf("expected 0 repairs when already synced, got %d", repaired)
	}

	// Missed writes while pref[2] is down
	c.SetNodeHealth(pref[2], false)
	if err := c.Put(sharedKeys[0], []byte("c1")); err != nil {
		t.Fatal(err)
	}
	if err := c.Put(unsharedKey, []byte("u1")); err != nil {
		t.Fatal(err)
	}
	c.SetNodeHealth(pref[2], true)

	// Also miss a write on pref[0] for sharedKeys[1] so AntiEntropySync repairs bidirectionally
	c.SetNodeHealth(pref[0], false)
	if err := c.Put(sharedKeys[1], []byte("c2-from-p2")); err != nil {
		t.Fatal(err)
	}
	c.SetNodeHealth(pref[0], true)

	repaired := c.AntiEntropySync(pref[0], pref[2])
	if repaired != 2 {
		t.Fatalf("expected AntiEntropySync to repair exactly 2 shared keys, got %d", repaired)
	}
	if vv, ok := c.DirectRead(pref[2], sharedKeys[0]); !ok || string(vv.Value) != "c1" {
		t.Fatalf("expected %s to have %s='c1' after anti-entropy, got %+v (%v)", pref[2], sharedKeys[0], vv, ok)
	}
	if vv, ok := c.DirectRead(pref[0], sharedKeys[1]); !ok || string(vv.Value) != "c2-from-p2" {
		t.Fatalf("expected %s to have %s='c2-from-p2' after bidirectional anti-entropy, got %+v (%v)", pref[0], sharedKeys[1], vv, ok)
	}
	if _, ok := c.DirectRead(pref[2], unsharedKey); ok {
		t.Fatalf("AntiEntropySync leaked non-owned key %s onto %s", unsharedKey, pref[2])
	}
	if again := c.AntiEntropySync(pref[0], pref[2]); again != 0 {
		t.Fatalf("expected 0 repairs on second sync, got %d", again)
	}
}

func TestValidationErrNotFoundHintsAndConcurrency(t *testing.T) {
	badConfigs := []ClusterConfig{
		{Nodes: []string{"n1", "n2"}, N: 0, R: 1, W: 1},
		{Nodes: []string{"n1", "n2"}, N: 3, R: 1, W: 1},
		{Nodes: []string{"n1", "n2", "n3"}, N: 3, R: 0, W: 2},
		{Nodes: []string{"n1", "n2", "n3"}, N: 3, R: 4, W: 2},
		{Nodes: []string{"n1", "n2", "n3"}, N: 3, R: 2, W: 0},
		{Nodes: []string{"n1", "n2", "n3"}, N: 3, R: 2, W: 4},
		{Nodes: []string{"n1", "n1", "n2"}, N: 3, R: 2, W: 2},
	}
	for i, cfg := range badConfigs {
		if _, err := NewCluster(cfg); err == nil {
			t.Fatalf("expected NewCluster error for bad config %d: %+v", i, cfg)
		}
	}

	c, err := NewCluster(ClusterConfig{
		Nodes:        []string{"n1", "n2", "n3", "n4", "n5"},
		N:            3,
		R:            2,
		W:            2,
		SloppyQuorum: true,
	})
	if err != nil {
		t.Fatal(err)
	}

	if _, err := c.Get("never-written"); !errors.Is(err, ErrNotFound) {
		t.Fatalf("expected ErrNotFound for missing key, got %v", err)
	}

	// Discover a preference node for "hint-key"
	if err := c.Put("hint-key", []byte("v0")); err != nil {
		t.Fatal(err)
	}
	var targetNode string
	for _, n := range []string{"n1", "n2", "n3", "n4", "n5"} {
		if _, ok := c.DirectRead(n, "hint-key"); ok {
			targetNode = n
			break
		}
	}

	// Write v1 while targetNode is down -> hint stored; FlushHints while down delivers 0
	c.SetNodeHealth(targetNode, false)
	if err := c.Put("hint-key", []byte("v1-hint")); err != nil {
		t.Fatal(err)
	}
	if delivered := c.FlushHints(); delivered != 0 {
		t.Fatalf("expected 0 hints delivered while %s is still down, got %d", targetNode, delivered)
	}

	// Bring targetNode up, write newer v2 directly via Put, then FlushHints: stale v1 hint must NOT overwrite v2!
	c.SetNodeHealth(targetNode, true)
	if err := c.Put("hint-key", []byte("v2-newer")); err != nil {
		t.Fatal(err)
	}
	if delivered := c.FlushHints(); delivered != 1 {
		t.Fatalf("expected 1 hint processed after %s recovered, got %d", targetNode, delivered)
	}
	if vv, ok := c.DirectRead(targetNode, "hint-key"); !ok || string(vv.Value) != "v2-newer" {
		t.Fatalf("stale hint overwrote newer v2 on %s: %+v", targetNode, vv)
	}

	// AntiEntropySync with down/unknown node returns 0
	c.SetNodeHealth("n1", false)
	if repaired := c.AntiEntropySync("n1", "n2"); repaired != 0 {
		t.Fatalf("expected 0 repairs when node is down, got %d", repaired)
	}
	c.SetNodeHealth("n1", true)
	if repaired := c.AntiEntropySync("n1", "unknown"); repaired != 0 {
		t.Fatalf("expected 0 repairs for unknown node, got %d", repaired)
	}

	// Concurrent operations under -race
	var wg sync.WaitGroup
	for g := 0; g < 6; g++ {
		wg.Add(1)
		go func(id int) {
			defer wg.Done()
			for i := 0; i < 30; i++ {
				k := fmt.Sprintf("race-key-%d", i%5)
				_ = c.Put(k, []byte(fmt.Sprintf("val-%d-%d", id, i)))
				_, _ = c.Get(k)
				if i%5 == 0 {
					c.SetNodeHealth("n5", (id+i)%2 == 0)
					_ = c.FlushHints()
					_ = c.AntiEntropySync("n1", "n2")
					_, _ = c.DirectRead("n1", k)
				}
			}
		}(g)
	}
	wg.Wait()
}
