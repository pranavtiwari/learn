package distkv

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sync"
	"testing"
)

func TestHashRingOwnershipAndChurn(t *testing.T) {
	r := NewHashRing(32)
	for _, id := range []string{"a", "b", "c"} {
		if err := r.AddNode(id); err != nil {
			t.Fatalf("AddNode: %v", err)
		}
	}
	if err := r.AddNode(""); err == nil {
		t.Fatal("empty node id must be rejected")
	}
	owner, ok := r.Owner("some-key")
	if !ok || owner == "" {
		t.Fatalf("Owner = %q,%v", owner, ok)
	}
	pref := r.PreferenceList("some-key", 3)
	if len(pref) != 3 {
		t.Fatalf("preference list = %v, want 3 distinct", pref)
	}
	seen := map[string]bool{}
	for _, p := range pref {
		if seen[p] {
			t.Fatalf("duplicate in preference list %v", pref)
		}
		seen[p] = true
	}
	if pref[0] != owner {
		t.Fatalf("preference[0]=%q != owner %q", pref[0], owner)
	}
	// Removing b must move only keys previously owned by b.
	keys := make([]string, 200)
	before := map[string]string{}
	for i := range keys {
		keys[i] = fmt.Sprintf("key-%d", i)
		before[keys[i]], _ = r.Owner(keys[i])
	}
	r.RemoveNode("b")
	moved, stayed := 0, 0
	for _, k := range keys {
		now, _ := r.Owner(k)
		if before[k] == "b" {
			if now == "b" || now == "" {
				t.Fatalf("key %s still owned by removed node", k)
			}
			moved++
		} else if now == before[k] {
			stayed++
		} else {
			t.Fatalf("key %s moved %s -> %s though owner was not removed", k, before[k], now)
		}
	}
	if moved == 0 || stayed == 0 {
		t.Fatalf("churn sanity: moved=%d stayed=%d", moved, stayed)
	}
	if got := r.Nodes(); len(got) != 2 {
		t.Fatalf("Nodes = %v", got)
	}
}

func TestWALReplayAndTornTail(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "wal.log")
	w, entries, err := OpenWAL(path)
	if err != nil || len(entries) != 0 {
		t.Fatalf("open empty: %v %v", entries, err)
	}
	for i := 1; i <= 3; i++ {
		if err := w.Append(LogEntry{Index: uint64(i), Term: 1, Op: OpPut, Key: fmt.Sprintf("k%d", i), Value: "v"}); err != nil {
			t.Fatalf("Append: %v", err)
		}
	}
	if err := w.Close(); err != nil {
		t.Fatal(err)
	}
	// Simulate a torn write: append garbage bytes.
	f, _ := os.OpenFile(path, os.O_APPEND|os.O_WRONLY, 0o644)
	_, _ = f.WriteString("\x00\x00\x00\x10partial")
	_ = f.Close()

	w2, entries, err := OpenWAL(path)
	if err != nil {
		t.Fatalf("reopen: %v", err)
	}
	defer w2.Close()
	if len(entries) != 3 {
		t.Fatalf("replayed %d entries, want 3 (torn tail truncated)", len(entries))
	}
	if fi, _ := os.Stat(path); fi.Size() >= 1000 {
		t.Fatalf("torn tail not truncated, size %d", fi.Size())
	}
	if err := w2.TruncateTo(1); err != nil {
		t.Fatalf("TruncateTo: %v", err)
	}
	if got := w2.Entries(); len(got) != 1 || got[0].Key != "k1" {
		t.Fatalf("after truncate: %+v", got)
	}
}

func TestKVStoreApplyAndSessions(t *testing.T) {
	s := NewKVStore()
	if !s.Apply(LogEntry{Index: 1, Op: OpPut, Key: "a", Value: "1", ClientID: "c1", Seq: 7}) {
		t.Fatal("first apply rejected")
	}
	if s.Apply(LogEntry{Index: 1, Op: OpPut, Key: "a", Value: "dup"}) {
		t.Fatal("duplicate index must not re-apply")
	}
	if v, ok := s.Get("a"); !ok || v != "1" {
		t.Fatalf("Get = %q,%v", v, ok)
	}
	if idx, ok := s.AppliedResult("c1", 7); !ok || idx != 1 {
		t.Fatalf("AppliedResult = %d,%v", idx, ok)
	}
	if _, ok := s.AppliedResult("c1", 8); ok {
		t.Fatal("future seq must not be reported applied")
	}
	s.Apply(LogEntry{Index: 2, Op: OpDelete, Key: "a"})
	if _, ok := s.Get("a"); ok {
		t.Fatal("deleted key still present")
	}
	snap := s.Snapshot()
	s2 := NewKVStore()
	s2.Restore(snap)
	if s2.LastApplied() != 2 {
		t.Fatalf("restored lastApplied=%d", s2.LastApplied())
	}
}

func newTestCluster(t *testing.T, shards, replicas int) *Cluster {
	t.Helper()
	c, err := NewCluster(filepath.Join(t.TempDir(), "cluster"), shards, replicas)
	if err != nil {
		t.Fatalf("NewCluster: %v", err)
	}
	return c
}

func TestClusterPutGetAcrossShards(t *testing.T) {
	c := newTestCluster(t, 4, 3)
	for i := 0; i < 10; i++ {
		key := fmt.Sprintf("key-%d", i)
		if _, err := c.Put(key, "val-"+key); err != nil {
			t.Fatalf("Put %s: %v", key, err)
		}
	}
	for i := 0; i < 10; i++ {
		key := fmt.Sprintf("key-%d", i)
		v, ok, err := c.Get(key)
		if err != nil || !ok || v != "val-"+key {
			t.Fatalf("Get %s = %q,%v,%v", key, v, ok, err)
		}
	}
	if _, err := c.Delete("key-7"); err != nil {
		t.Fatalf("Delete: %v", err)
	}
	if _, ok, err := c.Get("key-7"); err != nil || ok {
		t.Fatalf("deleted key visible: ok=%v err=%v", ok, err)
	}
	// Invalid cluster shapes.
	if _, err := NewCluster(t.TempDir(), 2, 2); err == nil {
		t.Fatal("even replica count must be rejected")
	}
	if _, err := NewCluster(t.TempDir(), 0, 3); err == nil {
		t.Fatal("zero shards must be rejected")
	}
}

func TestIdempotentRetry(t *testing.T) {
	c := newTestCluster(t, 2, 3)
	idx1, err := c.PutIdempotent("client-1", 1, "k", "v1")
	if err != nil {
		t.Fatal(err)
	}
	idx2, err := c.PutIdempotent("client-1", 1, "k", "OTHER")
	if err != nil {
		t.Fatal(err)
	}
	if idx1 != idx2 {
		t.Fatalf("retry got index %d, want original %d", idx2, idx1)
	}
	if v, _, _ := c.Get("k"); v != "v1" {
		t.Fatalf("retry overwrote value: %q", v)
	}
	idx3, err := c.PutIdempotent("client-1", 2, "k", "v2")
	if err != nil || idx3 <= idx1 {
		t.Fatalf("next seq = %d,%v want > %d", idx3, err, idx1)
	}
}

func TestLeaderCrashAndElectionPreservesData(t *testing.T) {
	c := newTestCluster(t, 1, 3)
	for i := 0; i < 5; i++ {
		if _, err := c.Put(fmt.Sprintf("k%d", i), "v"); err != nil {
			t.Fatal(err)
		}
	}
	leader, err := c.LeaderID(0)
	if err != nil {
		t.Fatal(err)
	}
	if err := c.CrashNode(leader); err != nil {
		t.Fatal(err)
	}
	if _, _, err := c.Get("k0"); !errors.Is(err, ErrNoLeader) {
		t.Fatalf("Get through dead leader = %v, want ErrNoLeader", err)
	}
	newLeader, err := c.TriggerElection(0)
	if err != nil {
		t.Fatalf("TriggerElection: %v", err)
	}
	if newLeader == leader {
		t.Fatal("dead node re-elected")
	}
	for i := 0; i < 5; i++ {
		if v, ok, err := c.Get(fmt.Sprintf("k%d", i)); err != nil || !ok || v != "v" {
			t.Fatalf("after election k%d = %q,%v,%v", i, v, ok, err)
		}
	}
	// Writes continue on the new leader.
	if _, err := c.Put("after", "failover"); err != nil {
		t.Fatalf("Put after failover: %v", err)
	}
	// Restarting the crashed node resyncs it from the new leader.
	if err := c.RestartNode(leader); err != nil {
		t.Fatalf("RestartNode: %v", err)
	}
	log, err := c.NodeLog(leader)
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, e := range log {
		if e.Key == "after" {
			found = true
		}
	}
	if !found {
		t.Fatalf("restarted node did not resync failover write; log=%+v", log)
	}
}

func TestPartitionedLeaderCannotCommit(t *testing.T) {
	c := newTestCluster(t, 1, 3)
	if _, err := c.Put("stable", "1"); err != nil {
		t.Fatal(err)
	}
	leader, _ := c.LeaderID(0)
	if err := c.IsolateNode(leader, true); err != nil {
		t.Fatal(err)
	}
	if _, err := c.Put("partitioned-write", "x"); !errors.Is(err, ErrUnavailable) {
		t.Fatalf("Put via partitioned leader = %v, want ErrUnavailable", err)
	}
	// Majority side elects a new leader and keeps committing.
	newLeader, err := c.TriggerElection(0)
	if err != nil {
		t.Fatalf("majority election: %v", err)
	}
	if newLeader == leader {
		t.Fatal("partitioned node elected")
	}
	if _, err := c.Put("majority-write", "y"); err != nil {
		t.Fatalf("majority Put: %v", err)
	}
	if _, ok, _ := c.Get("partitioned-write"); ok {
		t.Fatal("uncommitted partitioned write became visible")
	}
	// Heal + restart the minority node: its divergent tail is truncated.
	if err := c.IsolateNode(leader, false); err != nil {
		t.Fatal(err)
	}
	if err := c.CrashNode(leader); err != nil {
		t.Fatal(err)
	}
	if err := c.RestartNode(leader); err != nil {
		t.Fatal(err)
	}
	log, _ := c.NodeLog(leader)
	for _, e := range log {
		if e.Key == "partitioned-write" {
			t.Fatalf("divergent uncommitted entry survived resync: %+v", log)
		}
	}
	if v, ok, err := c.Get("majority-write"); err != nil || !ok || v != "y" {
		t.Fatalf("majority write lost: %q,%v,%v", v, ok, err)
	}
}

func TestSnapshotAndRestartRecovery(t *testing.T) {
	c := newTestCluster(t, 1, 3)
	for i := 0; i < 5; i++ {
		if _, err := c.Put(fmt.Sprintf("k%d", i), fmt.Sprintf("v%d", i)); err != nil {
			t.Fatal(err)
		}
	}
	leader, _ := c.LeaderID(0)
	if err := c.SnapshotNode(leader); err != nil {
		t.Fatalf("SnapshotNode: %v", err)
	}
	if _, err := c.Put("post-snapshot", "z"); err != nil {
		t.Fatal(err)
	}
	if err := c.CrashNode(leader); err != nil {
		t.Fatal(err)
	}
	if err := c.RestartNode(leader); err != nil {
		t.Fatalf("RestartNode after snapshot: %v", err)
	}
	// Node was demoted on restart; elect the most advanced node and verify.
	if _, err := c.TriggerElection(0); err != nil {
		t.Fatalf("election: %v", err)
	}
	for i := 0; i < 5; i++ {
		if v, ok, err := c.Get(fmt.Sprintf("k%d", i)); err != nil || !ok || v != fmt.Sprintf("v%d", i) {
			t.Fatalf("k%d after snapshot recovery = %q,%v,%v", i, v, ok, err)
		}
	}
	if v, ok, err := c.Get("post-snapshot"); err != nil || !ok || v != "z" {
		t.Fatalf("post-snapshot write lost: %q,%v,%v", v, ok, err)
	}
	if err := c.SnapshotNode("no-such-node"); !errors.Is(err, ErrNodeNotFound) {
		t.Fatalf("SnapshotNode unknown = %v", err)
	}
}

func TestConcurrentClients(t *testing.T) {
	c := newTestCluster(t, 4, 3)
	var wg sync.WaitGroup
	for g := 0; g < 4; g++ {
		wg.Add(1)
		go func(g int) {
			defer wg.Done()
			for i := 0; i < 6; i++ {
				key := fmt.Sprintf("g%d-k%d", g, i)
				if _, err := c.Put(key, "v"); err != nil {
					t.Errorf("concurrent Put %s: %v", key, err)
					return
				}
			}
		}(g)
	}
	wg.Wait()
	for g := 0; g < 4; g++ {
		for i := 0; i < 6; i++ {
			key := fmt.Sprintf("g%d-k%d", g, i)
			if _, ok, err := c.Get(key); err != nil || !ok {
				t.Fatalf("lost concurrent write %s: ok=%v err=%v", key, ok, err)
			}
		}
	}
}

func TestUnknownNodeAndShardErrors(t *testing.T) {
	c := newTestCluster(t, 1, 3)
	if err := c.CrashNode("nope"); !errors.Is(err, ErrNodeNotFound) {
		t.Fatalf("CrashNode = %v", err)
	}
	if _, err := c.LeaderID(99); !errors.Is(err, ErrShardNotFound) {
		t.Fatalf("LeaderID = %v", err)
	}
	if _, err := c.CommitIndex("nope"); !errors.Is(err, ErrNodeNotFound) {
		t.Fatalf("CommitIndex = %v", err)
	}
}

func TestPutIdempotentSeqZeroAndExactHistory(t *testing.T) {
	c := newTestCluster(t, 1, 3)
	idx0, err := c.PutIdempotent("client-z", 0, "k", "v0")
	if err != nil {
		t.Fatal(err)
	}
	// Retry of seq=0 must return idx0 without re-applying.
	idx0Retry, err := c.PutIdempotent("client-z", 0, "k", "OVERWRITE")
	if err != nil || idx0Retry != idx0 {
		t.Fatalf("seq=0 retry = %d,%v want %d", idx0Retry, err, idx0)
	}
	if v, _, _ := c.Get("k"); v != "v0" {
		t.Fatalf("seq=0 retry overwrote value: %q", v)
	}
	idx1, err := c.PutIdempotent("client-z", 1, "k", "v1")
	if err != nil || idx1 <= idx0 {
		t.Fatalf("seq=1 = %d,%v", idx1, err)
	}
	// Out-of-order retry of seq=0 after seq=1 must still return idx0, not idx1.
	idx0Late, err := c.PutIdempotent("client-z", 0, "k", "OVERWRITE2")
	if err != nil || idx0Late != idx0 {
		t.Fatalf("late seq=0 retry = %d,%v want %d", idx0Late, err, idx0)
	}
	if v, _, _ := c.Get("k"); v != "v1" {
		t.Fatalf("late seq=0 retry overwrote value: %q", v)
	}
}

func TestClusterReopenReplaysPostSnapshotWAL(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "cluster")
	c, err := NewCluster(dir, 1, 3)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := c.Put("before", "1"); err != nil {
		t.Fatal(err)
	}
	leader, _ := c.LeaderID(0)
	if err := c.SnapshotNode(leader); err != nil {
		t.Fatal(err)
	}
	if _, err := c.Put("after-snap", "2"); err != nil {
		t.Fatal(err)
	}
	// Close all WAL handles to simulate clean cluster restart from disk.
	for r := 0; r < 3; r++ {
		if err := c.CrashNode(fmt.Sprintf("shard-0-node-%d", r)); err != nil {
			t.Fatal(err)
		}
	}

	reopened, err := NewCluster(dir, 1, 3)
	if err != nil {
		t.Fatalf("reopen NewCluster: %v", err)
	}
	for r := 0; r < 3; r++ {
		id := fmt.Sprintf("shard-0-node-%d", r)
		defer reopened.CrashNode(id)
	}
	if v, ok, err := reopened.Get("before"); err != nil || !ok || v != "1" {
		t.Fatalf("before-snapshot key = %q,%v,%v want 1,true,nil", v, ok, err)
	}
	if v, ok, err := reopened.Get("after-snap"); err != nil || !ok || v != "2" {
		t.Fatalf("post-snapshot WAL key = %q,%v,%v want 2,true,nil", v, ok, err)
	}
}

func TestPartitionedLeaderRejectsIdempotentRetry(t *testing.T) {
	c := newTestCluster(t, 1, 3)
	idx, err := c.PutIdempotent("cli-1", 1, "k", "v1")
	if err != nil {
		t.Fatal(err)
	}
	leader, err := c.LeaderID(0)
	if err != nil {
		t.Fatal(err)
	}
	if err := c.IsolateNode(leader, true); err != nil {
		t.Fatal(err)
	}
	// Stale partitioned leader must NOT serve cached AppliedResult without quorum.
	if _, err := c.PutIdempotent("cli-1", 1, "k", "v1"); !errors.Is(err, ErrUnavailable) {
		t.Fatalf("partitioned idempotent retry err = %v, want ErrUnavailable", err)
	}
	if err := c.IsolateNode(leader, false); err != nil {
		t.Fatal(err)
	}
	retryIdx, err := c.PutIdempotent("cli-1", 1, "k", "v1")
	if err != nil || retryIdx != idx {
		t.Fatalf("healed idempotent retry = (%d,%v), want (%d,nil)", retryIdx, err, idx)
	}
}

func BenchmarkClusterPutGet(b *testing.B) {
	c, err := NewCluster(filepath.Join(b.TempDir(), "cluster"), 4, 3)
	if err != nil {
		b.Fatal(err)
	}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		key := fmt.Sprintf("k-%d", i&255)
		if _, err := c.Put(key, "val"); err != nil {
			b.Fatal(err)
		}
		if _, _, err := c.Get(key); err != nil {
			b.Fatal(err)
		}
	}
}
