package streamproc

import (
	"math/rand"
	"sort"
	"testing"
)

func mustEngine(t *testing.T, cfg Config) *Engine {
	t.Helper()
	e, err := NewEngine(cfg)
	if err != nil {
		t.Fatal(err)
	}
	return e
}
func add(t *testing.T, e *Engine, ev Event) {
	t.Helper()
	if err := e.Add(ev); err != nil {
		t.Fatal(err)
	}
}
func find(results []WindowResult, key string, start int64) *WindowResult {
	for i := range results {
		if results[i].Key == key && results[i].Start == start {
			return &results[i]
		}
	}
	return nil
}

func TestTumblingWatermarkMultiPartition(t *testing.T) {
	e := mustEngine(t, Config{Kind: Tumbling, Size: 10, OutOfOrderBound: 0})
	// both partitions seen; global wm = min partition max
	add(t, e, Event{Key: "a", Value: 1, EventTime: 1, Partition: 0})
	add(t, e, Event{Key: "a", Value: 2, EventTime: 2, Partition: 1})
	add(t, e, Event{Key: "a", Value: 3, EventTime: 12, Partition: 0})
	if wm, ok := e.Watermark(); !ok || wm != 2 {
		t.Fatalf("wm=%d ok=%v want 2,true (min over partitions)", wm, ok)
	}
	if got := e.Drain(); len(got) != 0 {
		t.Fatalf("fired early %v", got)
	}
	// push p1 forward: wm=min(12,12)=12 fires [0,10)
	add(t, e, Event{Key: "b", Value: 5, EventTime: 12, Partition: 1})
	if wm, _ := e.Watermark(); wm != 12 {
		t.Fatalf("wm=%d want 12", wm)
	}
	got := e.Drain()
	r := find(got, "a", 0)
	if r == nil || r.Sum != 3 || r.Count != 2 || r.End != 10 || r.Late {
		t.Fatalf("window a[0,10)=%+v all=%v", r, got)
	}
	// monotonic: old event on p0 does not retreat wm (and is late -> dead, lateness 0)
	add(t, e, Event{Key: "a", Value: 100, EventTime: 3, Partition: 0})
	if wm, _ := e.Watermark(); wm != 12 {
		t.Fatalf("wm retreated to %d", wm)
	}
	if dl := e.DeadLetters(); len(dl) != 1 || dl[0].Value != 100 {
		t.Fatalf("dead=%v want late 100 dead-lettered", dl)
	}
	// Flush fires remaining deterministically sorted by end,start,key
	rest := e.Flush()
	if len(rest) != 2 {
		t.Fatalf("flush=%v want a[10,20) and b[10,20)", rest)
	}
	if rest[0].Key != "a" || rest[1].Key != "b" || rest[0].Sum != 3 || rest[1].Sum != 5 {
		t.Fatalf("flush order/content %v", rest)
	}
	if again := e.Flush(); len(again) != 0 {
		t.Fatalf("second flush re-emitted %v", again)
	}
}

func TestOutOfOrderBoundAndAdvanceWatermark(t *testing.T) {
	e := mustEngine(t, Config{Kind: Tumbling, Size: 10, OutOfOrderBound: 5})
	add(t, e, Event{Key: "k", Value: 1, EventTime: 9, Partition: 0})
	// wm = 9-5=4, out-of-order event at 5 still on time for [0,10)
	if wm, _ := e.Watermark(); wm != 4 {
		t.Fatalf("wm=%d want 4", wm)
	}
	add(t, e, Event{Key: "k", Value: 2, EventTime: 5, Partition: 0})
	add(t, e, Event{Key: "k", Value: 4, EventTime: 20, Partition: 0}) // wm=15 fires [0,10)
	got := e.Drain()
	r := find(got, "k", 0)
	if r == nil || r.Sum != 3 || r.Count != 2 {
		t.Fatalf("r=%+v got=%v", r, got)
	}
	// explicit idle-partition advance: no new events needed to fire [10,20)
	add(t, e, Event{Key: "k", Value: 8, EventTime: 21, Partition: 0}) // wm=16, no fire of [20,30)
	if err := e.AdvanceWatermark(0, 30); err != nil {
		t.Fatal(err)
	}
	got = e.Drain()
	r10 := find(got, "k", 10)
	r20 := find(got, "k", 20)
	// [10,20) empty -> no result; [20,30) = 4+8
	if r10 != nil || r20 == nil || r20.Sum != 12 || r20.Count != 2 {
		t.Fatalf("after advance got=%v r10=%v r20=%v", got, r10, r20)
	}
}

func TestSlidingWindows(t *testing.T) {
	e := mustEngine(t, Config{Kind: Sliding, Size: 10, Slide: 5})
	add(t, e, Event{Key: "s", Value: 1, EventTime: 7, Partition: 0})
	add(t, e, Event{Key: "s", Value: 2, EventTime: 12, Partition: 0})
	// wm=12 already fired [0,10) into Drain; Flush returns the rest, in order
	rest := append(e.Drain(), e.Flush()...)
	// t=7 in [0,10),[5,15); t=12 in [5,15),[10,20)
	want := []WindowResult{
		{Key: "s", Start: 0, End: 10, Sum: 1, Count: 1},
		{Key: "s", Start: 5, End: 15, Sum: 3, Count: 2},
		{Key: "s", Start: 10, End: 20, Sum: 2, Count: 1},
	}
	if len(rest) != len(want) {
		t.Fatalf("flush=%v want %v", rest, want)
	}
	for i := range want {
		if rest[i] != want[i] {
			t.Fatalf("[%d]=%+v want %+v (all %v)", i, rest[i], want[i], rest)
		}
	}
}

func TestAllowedLatenessUpdateThenDeadLetter(t *testing.T) {
	e := mustEngine(t, Config{Kind: Tumbling, Size: 10, AllowedLateness: 10})
	add(t, e, Event{Key: "a", Value: 1, EventTime: 1, Partition: 0})
	add(t, e, Event{Key: "x", Value: 9, EventTime: 15, Partition: 0}) // wm=15 fires a[0,10), retained until 20
	got := e.Drain()
	if r := find(got, "a", 0); r == nil || r.Sum != 1 || r.Late {
		t.Fatalf("initial=%v", got)
	}
	// late but within lateness: immediate Late update, not dead
	add(t, e, Event{Key: "a", Value: 2, EventTime: 4, Partition: 0})
	got = e.Drain()
	if r := find(got, "a", 0); r == nil || !r.Late || r.Sum != 3 || r.Count != 2 {
		t.Fatalf("late update=%v", got)
	}
	if len(e.DeadLetters()) != 0 {
		t.Fatalf("dl=%v", e.DeadLetters())
	}
	// push wm to 20: cleanup at end+lateness=20; event at 3 now dead
	add(t, e, Event{Key: "y", Value: 1, EventTime: 20, Partition: 0})
	e.Drain()
	add(t, e, Event{Key: "a", Value: 100, EventTime: 3, Partition: 0})
	if got := e.Drain(); len(got) != 0 {
		t.Fatalf("post-cleanup emissions %v", got)
	}
	dl := e.DeadLetters()
	if len(dl) != 1 || dl[0].Value != 100 || dl[0].EventTime != 3 {
		t.Fatalf("dl=%v", dl)
	}
}

func TestLateWindowCreatedWithinLateness(t *testing.T) {
	e := mustEngine(t, Config{Kind: Tumbling, Size: 10, AllowedLateness: 100})
	add(t, e, Event{Key: "z", Value: 1, EventTime: 25, Partition: 0}) // wm=25
	// first event for [0,10) arrives late but within lateness -> Late emission, not dead
	add(t, e, Event{Key: "a", Value: 7, EventTime: 2, Partition: 0})
	got := e.Drain()
	if r := find(got, "a", 0); r == nil || !r.Late || r.Sum != 7 {
		t.Fatalf("got=%v", got)
	}
	if len(e.DeadLetters()) != 0 {
		t.Fatalf("dl=%v", e.DeadLetters())
	}
}

func TestSessionWindowsMerge(t *testing.T) {
	e := mustEngine(t, Config{Kind: Session, Gap: 10})
	add(t, e, Event{Key: "u", Value: 1, EventTime: 0, Partition: 0})  // [0,10)
	add(t, e, Event{Key: "u", Value: 2, EventTime: 5, Partition: 0})  // merges -> [0,15)
	add(t, e, Event{Key: "u", Value: 4, EventTime: 30, Partition: 0}) // [30,40), wm=30 fires first
	got := e.Drain()
	r := find(got, "u", 0)
	if r == nil || r.End != 15 || r.Sum != 3 || r.Count != 2 {
		t.Fatalf("session1 got=%v", got)
	}
	rest := e.Flush()
	if len(rest) != 1 || rest[0].Start != 30 || rest[0].End != 40 || rest[0].Sum != 4 {
		t.Fatalf("flush=%v", rest)
	}
	// bridging event merges two sessions when gap allows (fresh engine)
	e2 := mustEngine(t, Config{Kind: Session, Gap: 10, OutOfOrderBound: 1000})
	add(t, e2, Event{Key: "u", Value: 1, EventTime: 0, Partition: 0})
	add(t, e2, Event{Key: "u", Value: 4, EventTime: 18, Partition: 0}) // [18,28)
	add(t, e2, Event{Key: "u", Value: 2, EventTime: 9, Partition: 0})  // [9,19) bridges both -> [0,28)
	rest = e2.Flush()
	if len(rest) != 1 || rest[0].Start != 0 || rest[0].End != 28 || rest[0].Sum != 7 || rest[0].Count != 3 {
		t.Fatalf("bridged=%v", rest)
	}
}

func TestErrorsAndDeterministicShuffle(t *testing.T) {
	for _, cfg := range []Config{
		{Kind: Tumbling, Size: 0}, {Kind: Sliding, Size: 10, Slide: -1},
		{Kind: Session, Gap: 0}, {Kind: WindowKind(99), Size: 10},
		{Kind: Tumbling, Size: 10, AllowedLateness: -1},
		{Kind: Tumbling, Size: 10, OutOfOrderBound: -1},
	} {
		if _, err := NewEngine(cfg); err == nil {
			t.Fatalf("cfg %+v should error", cfg)
		}
	}
	e := mustEngine(t, Config{Kind: Tumbling, Size: 10, OutOfOrderBound: 1000})
	if err := e.Add(Event{EventTime: -1}); err == nil {
		t.Fatal("negative time")
	}
	if err := e.Add(Event{Partition: -1}); err == nil {
		t.Fatal("negative partition")
	}
	if err := e.AdvanceWatermark(-1, 5); err == nil {
		t.Fatal("negative partition advance")
	}
	if err := e.AdvanceWatermark(0, -5); err == nil {
		t.Fatal("negative ts advance")
	}
	if _, ok := mustEngine(t, Config{Kind: Tumbling, Size: 10}).Watermark(); ok {
		t.Fatal("fresh engine should have no watermark")
	}
	// sliding default slide=size
	e2 := mustEngine(t, Config{Kind: Sliding, Size: 10})
	add(t, e2, Event{Key: "d", Value: 3, EventTime: 3, Partition: 0})
	if rest := e2.Flush(); len(rest) != 1 || rest[0].Start != 0 {
		t.Fatalf("default slide %v", rest)
	}
	// deterministic shuffle vs sorted reference (bounded lateness holds wm back)
	rng := rand.New(rand.NewSource(42))
	var evs []Event
	ref := map[int64]int64{}
	refCnt := map[int64]int64{}
	for i := 0; i < 200; i++ {
		ev := Event{Key: "k", Value: int64(rng.Intn(10)), EventTime: int64(rng.Intn(50)), Partition: 0}
		evs = append(evs, ev)
		w := (ev.EventTime / 10) * 10
		ref[w] += ev.Value
		refCnt[w]++
	}
	shuffled := append([]Event{}, evs...)
	rng.Shuffle(len(shuffled), func(i, j int) { shuffled[i], shuffled[j] = shuffled[j], shuffled[i] })
	e3 := mustEngine(t, Config{Kind: Tumbling, Size: 10, OutOfOrderBound: 1000})
	for _, ev := range shuffled {
		add(t, e3, ev)
	}
	got := e3.Flush()
	if len(got) != len(ref) {
		t.Fatalf("windows %d want %d (%v)", len(got), len(ref), got)
	}
	keys := []int64{}
	for k := range ref {
		keys = append(keys, k)
	}
	sort.Slice(keys, func(i, j int) bool { return keys[i] < keys[j] })
	for i, s := range keys {
		if got[i].Start != s || got[i].Sum != ref[s] || got[i].Count != refCnt[s] {
			t.Fatalf("[%d]=%+v want start=%d sum=%d cnt=%d", i, got[i], s, ref[s], refCnt[s])
		}
	}
	if len(e3.DeadLetters()) != 0 {
		t.Fatalf("dl=%v", e3.DeadLetters())
	}
}

func BenchmarkAdd(b *testing.B) {
	e, err := NewEngine(Config{Kind: Tumbling, Size: 100, OutOfOrderBound: 100000})
	if err != nil {
		b.Fatal(err)
	}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_ = e.Add(Event{Key: "k", Value: 1, EventTime: int64(i % 1000), Partition: 0})
	}
	_ = e.Drain()
}
