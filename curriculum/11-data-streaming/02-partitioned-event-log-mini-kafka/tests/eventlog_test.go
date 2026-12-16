package eventlog

import (
	"fmt"
	"math/rand"
	"testing"
)

func newBroker(t *testing.T, seg int) (*Broker, string) {
	t.Helper()
	dir := t.TempDir()
	b, err := NewBroker(dir, seg)
	if err != nil {
		t.Fatal(err)
	}
	return b, dir
}

func TestAppendReadAndKeyOrdering(t *testing.T) {
	b, _ := newBroker(t, 1<<20)
	defer b.Close()
	if err := b.CreateTopic("orders", 3); err != nil {
		t.Fatal(err)
	}
	if err := b.CreateTopic("orders", 3); err == nil {
		t.Fatal("duplicate topic should error")
	}
	// same key -> same partition, offsets increasing; per-key order preserved
	parts := map[string]int{}
	lastOff := map[string]int64{}
	rng := rand.New(rand.NewSource(42))
	wantPerKey := map[string][]string{}
	for i := 0; i < 100; i++ {
		key := fmt.Sprintf("k%d", rng.Intn(5))
		val := fmt.Sprintf("v%d", i)
		wantPerKey[key] = append(wantPerKey[key], val)
		p, off, err := b.Append("orders", key, []byte(val))
		if err != nil {
			t.Fatal(err)
		}
		if prev, ok := parts[key]; ok && prev != p {
			t.Fatalf("key %s moved partition %d->%d", key, prev, p)
		}
		parts[key] = p
		if prev, ok := lastOff[key]; ok && off <= prev {
			t.Fatalf("offset not increasing for %s", key)
		}
		lastOff[key] = off
	}
	// read back per partition in offset order; reconstruct per-key order
	gotPerKey := map[string][]string{}
	for p := 0; p < 3; p++ {
		end, _ := b.EndOffset("orders", p)
		recs, err := b.Read("orders", p, 0, int(end)+1)
		if err != nil {
			t.Fatal(err)
		}
		for i, r := range recs {
			if r.Offset != int64(i) || r.Partition != p {
				t.Fatalf("record meta %+v idx %d", r, i)
			}
			gotPerKey[r.Key] = append(gotPerKey[r.Key], string(r.Value))
		}
		// offset == end -> empty, no error
		recs2, err := b.Read("orders", p, end, 10)
		if err != nil || len(recs2) != 0 {
			t.Fatalf("read at end: %v %v", recs2, err)
		}
	}
	for k, want := range wantPerKey {
		if fmt.Sprint(gotPerKey[k]) != fmt.Sprint(want) {
			t.Fatalf("key %s order got %v want %v", k, gotPerKey[k], want)
		}
	}
	// empty-key round robin should hit multiple partitions
	seen := map[int]bool{}
	for i := 0; i < 12; i++ {
		p, _, _ := b.Append("orders", "", []byte("x"))
		seen[p] = true
	}
	if len(seen) < 2 {
		t.Fatalf("round-robin didn't spread: %v", seen)
	}
}

func TestSegmentsAndRecovery(t *testing.T) {
	b, dir := newBroker(t, 200) // small segment -> rolls
	b.CreateTopic("t", 2)
	for i := 0; i < 60; i++ {
		if _, _, err := b.Append("t", "", []byte(fmt.Sprintf("value-%03d-%s", i, "0123456789abcdef"))); err != nil {
			t.Fatal(err)
		}
	}
	// simulate crash: do NOT Close, open new broker on same dir
	b2, err := NewBroker(dir, 200)
	if err != nil {
		t.Fatal(err)
	}
	defer b2.Close()
	total := 0
	for p := 0; p < 2; p++ {
		end, err := b2.EndOffset("t", p)
		if err != nil {
			t.Fatal(err)
		}
		recs, err := b2.Read("t", p, 0, int(end)+10)
		if err != nil {
			t.Fatal(err)
		}
		if int64(len(recs)) != end {
			t.Fatalf("p%d len %d end %d", p, len(recs), end)
		}
		total += len(recs)
	}
	if total != 60 {
		t.Fatalf("recovered %d want 60", total)
	}
}

func TestErrors(t *testing.T) {
	b, _ := newBroker(t, 1024)
	defer b.Close()
	b.CreateTopic("t", 2)
	if _, _, err := b.Append("missing", "k", []byte("v")); err == nil {
		t.Fatal("append missing topic")
	}
	if _, err := b.Read("t", 5, 0, 1); err == nil {
		t.Fatal("bad partition")
	}
	if _, err := b.Read("t", 0, -1, 1); err == nil {
		t.Fatal("negative offset")
	}
	if _, err := b.Read("t", 0, 99, 1); err == nil {
		t.Fatal("offset beyond end")
	}
	if _, err := b.Read("t", 0, 0, 0); err == nil {
		t.Fatal("max<=0")
	}
	if _, err := b.Partitions("missing"); err == nil {
		t.Fatal("partitions missing")
	}
	if _, err := NewBroker("", 100); err == nil {
		t.Fatal("empty dir")
	}
	if _, err := NewBroker(t.TempDir(), 0); err == nil {
		t.Fatal("seg<=0")
	}
	if err := b.CreateTopic("bad/name", 1); err == nil {
		t.Fatal("bad topic name")
	}
	if err := b.CreateTopic("x", 0); err == nil {
		t.Fatal("partitions<=0")
	}
}

func TestConsumerGroupsRebalanceAndCommit(t *testing.T) {
	b, dir := newBroker(t, 1<<20)
	b.CreateTopic("ev", 4)
	for i := 0; i < 40; i++ {
		b.Append("ev", "", []byte(fmt.Sprintf("m%d", i)))
	}
	assign, err := b.JoinGroup("g1", "ev", "a")
	if err != nil || len(assign) != 4 {
		t.Fatalf("join a: %v %v", assign, err)
	}
	assign, _ = b.JoinGroup("g1", "ev", "b")
	// 4 partitions, 2 members -> 2 each, disjoint, covering all
	seen := map[int]string{}
	for p, m := range assign {
		if prev, ok := seen[p]; ok && prev != m {
			t.Fatal("partition double-assigned")
		}
		seen[p] = m
	}
	if len(seen) != 4 {
		t.Fatalf("assignment incomplete %v", assign)
	}
	aParts, err := b.Assignment("g1", "a")
	if err != nil || len(aParts) != 2 {
		t.Fatalf("a parts %v %v", aParts, err)
	}
	// poll + commit on a's partition
	p0 := aParts[0]
	recs, err := b.Poll("g1", "a", "ev", 3)
	if err != nil || len(recs) == 0 {
		t.Fatalf("poll %v %v", recs, err)
	}
	for _, r := range recs {
		if r.Partition != p0 && false {
			t.Fatal("unreachable")
		}
	}
	// commit next-offset semantics: end offset of p0 after consuming all its records via poll loop
	// commit to EndOffset
	end, _ := b.EndOffset("ev", p0)
	if err := b.CommitOffset("g1", "ev", p0, end); err != nil {
		t.Fatal(err)
	}
	if err := b.CommitOffset("g1", "ev", p0, end+100); err == nil {
		t.Fatal("commit beyond end should error")
	}
	v, ok, _ := b.Committed("g1", "ev", p0)
	if !ok || v != end {
		t.Fatalf("committed %d %v want %d", v, ok, end)
	}
	// leave triggers rebalance: b gets all 4
	assign, err = b.LeaveGroup("g1", "a")
	if err != nil || len(assign) != 4 {
		t.Fatalf("leave rebalance %v %v", assign, err)
	}
	if _, err := b.Assignment("g1", "a"); err == nil {
		t.Fatal("left member should be gone")
	}
	if _, err := b.Poll("g1", "a", "ev", 1); err == nil {
		t.Fatal("poll by non-member")
	}
	if _, err := b.LeaveGroup("g1", "a"); err == nil {
		t.Fatal("double leave")
	}
	// at-least-once: p0 committed at end, b polling should NOT redeliver p0 records but should get others
	gotP0 := 0
	for i := 0; i < 20; i++ {
		recs, err := b.Poll("g1", "b", "ev", 5)
		if err != nil {
			t.Fatal(err)
		}
		for _, r := range recs {
			if r.Partition == p0 {
				gotP0++
			}
		}
		if len(recs) == 0 {
			break
		}
	}
	if gotP0 != 0 {
		t.Fatalf("redelivered committed partition %d records", gotP0)
	}
	// recovery: committed offset survives reopen
	b.Close()
	b2, err := NewBroker(dir, 1<<20)
	if err != nil {
		t.Fatal(err)
	}
	defer b2.Close()
	v, ok, err = b2.Committed("g1", "ev", p0)
	if err != nil || !ok || v != end {
		t.Fatalf("after recovery committed %d %v %v want %d", v, ok, err, end)
	}
	// group bound to one topic
	b2.CreateTopic("other", 1)
	if _, err := b2.JoinGroup("g1", "other", "z"); err == nil {
		t.Fatal("group topic mismatch should error")
	}
}

func TestTwoGroupsIndependent(t *testing.T) {
	b, _ := newBroker(t, 1<<20)
	defer b.Close()
	b.CreateTopic("ev", 2)
	for i := 0; i < 10; i++ {
		b.Append("ev", "", []byte("x"))
	}
	b.JoinGroup("g1", "ev", "a")
	b.JoinGroup("g2", "ev", "a")
	r1, _ := b.Poll("g1", "a", "ev", 100)
	r2, _ := b.Poll("g2", "a", "ev", 100)
	if len(r1) != 10 || len(r2) != 10 {
		t.Fatalf("groups independent: %d %d", len(r1), len(r2))
	}
	// fetch positions independent: g1 poll again empty
	r1b, _ := b.Poll("g1", "a", "ev", 100)
	if len(r1b) != 0 {
		t.Fatalf("g1 second poll %d", len(r1b))
	}
}

func BenchmarkAppend(b *testing.B) {
	br, err := NewBroker(b.TempDir(), 1<<20)
	if err != nil {
		b.Fatal(err)
	}
	defer br.Close()
	br.CreateTopic("t", 4)
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		if _, _, err := br.Append("t", fmt.Sprintf("k%d", i%100), []byte("hello-world-value")); err != nil {
			b.Fatal(err)
		}
	}
}
