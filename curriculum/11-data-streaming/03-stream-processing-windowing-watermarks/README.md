# Lesson 11-03: Stream Processing: Event-Time Windowing & Watermarks

**Track:** `11-data-streaming` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 105 min  
**Prerequisite:** 11-02

> Reference: Akidau et al., *The Dataflow Model* (VLDB 2015); [Kafka](../../../papers/kafka.md) and [Lamport Clocks](../../../papers/lamport-clocks.md). Self-contained: event and partition types are defined locally and do not import `11-02`'s broker.

---

## 1. Why This Matters

Every distributed stream processor faces an unavoidable gap between **event time** (when an action occurred on a user's device, sensor, or checkout service) and **processing time** (when the record reached the aggregator). Mobile clients go offline in tunnels and flush buffered telemetry minutes later; Kafka partitions experience asymmetric consumer lag; upstream retries reorder packets across network paths. If you aggregate by processing time, a brief network stall shifts metrics into the wrong minute bucket and makes historical replays non-reproducible.

Event-time windowing solves reproducibility by assigning each event to windows determined solely by `EventTime`. Yet that creates a fundamental dilemma: **how long should the engine wait for late records before emitting a result?** Wait forever and downstream dashboards never update while memory grows unbounded; emit too early and out-of-order records get dropped. Production engines (Apache Flink, Apache Beam, Kafka Streams) answer this with **watermarks** and **allowed lateness**—explicitly trading off latency, completeness, and state retention.

---

## 2. Core Mental Model

### Watermarks Across Multiple Partitions

A watermark `W` is the engine's monotonic estimate that no new on-time events with `EventTime < W` will arrive. Each input partition tracks its own `maxSeen` event time and heuristic bound `partWM[p] = maxSeen[p] - OutOfOrderBound` (or an explicit floor set by `AdvanceWatermark(p, ts)` when a partition goes idle). The global watermark is the **minimum** across all tracked partitions, clamped so it never retreats:

```text
Partition 0:  events up to t=12 (bound=2) -> partWM[0] = 10  ──┐
Partition 1:  events up to t=5  (bound=2) -> partWM[1] = 3   ──┼──► global WM = max(prevWM, min(10, 3)) = 3
Partition 2:  idle, AdvanceWatermark(2, 8) -> partWM[2] = 8  ──┘

Window [0, 10): fires (Late=false) once WM >= 10
                retained for late updates until WM >= 10 + AllowedLateness
                purged once WM >= 10 + AllowedLateness
```

Notice why the global watermark tracks the *slowest* partition: if Partition 0 is at `t = 12` while Partition 1 is still at `t = 5`, window `[0, 10)` is not complete yet because Partition 1 can still deliver events in `[5, 10)`. Conversely, if Partition 2 stops producing traffic altogether, `AdvanceWatermark(2, ts)` prevents that idle partition from pinning the global watermark forever.

### Window Semantics: Tumbling, Sliding, and Session

Every window covers a half-open interval `[Start, End)` per `Key`:

- **Tumbling (`Size > 0`):** Fixed, non-overlapping buckets aligned to zero: `start = (t / Size) * Size`, `end = start + Size`. Every event belongs to exactly one window.
- **Sliding (`Size > 0`, `Slide >= 0`):** Overlapping buckets of width `Size` stepped every `Slide` units (if `Slide == 0`, it defaults to `Size`). An event at `t >= 0` belongs to every aligned start `s >= 0` such that `s <= t < s + Size`.
- **Session (`Gap > 0`):** Data-driven activity bursts per `Key`. Each arrival creates a candidate interval `[t, t + Gap)`. Any existing retained sessions for that `Key` that **overlap or touch** (`start <= w.end && w.start <= end`) merge into one window `[minStart, maxEnd)` summing `Sum` and `Count`. A late bridging event can join two previously separate sessions into one combined session.

### Firing, Late Updates, Dead Letters, and Flushing

Separating **firing** (`WM >= End`), **cleanup** (`WM >= End + AllowedLateness`), and **arrival** keeps state transitions deterministic:

1. **Watermark advancement:** On each `Add` or `AdvanceWatermark`, update `partMax`/`partWM` and recompute the global monotonic `watermark` *before* classifying the arriving event.
2. **Classification on arrival:**
   - If every window assigned to the event has `WM >= End + AllowedLateness` (or a retained fired window has already crossed that cleanup threshold), the event is dead and appended to `DeadLetters()`. For sliding windows, if some windows are dead and others are still within lateness, the event updates only the alive windows.
   - If a window is already fired (still retained because `WM < End + AllowedLateness`), update `Sum` and `Count` and immediately enqueue a `WindowResult` with `Late = true`.
   - If an event arrives after `WM >= End` for a window that never existed before (within allowed lateness), create it, mark it fired, and immediately enqueue `Late = true`.
   - For sessions: merging with at least one already-fired session produces a merged fired session and immediately enqueues `Late = true`.
3. **Sweep after insertion:** Fire all unfired windows where `WM >= End`, sorted deterministically by `(End, Start, Key)`, queuing them with `Late = false`. Then delete all fired windows where `WM >= End + AllowedLateness`.
4. **`Flush()` vs `Drain()`:** `Drain()` returns and clears the queued watermark/late emissions. `Flush()` fires all remaining unfired windows directly (sorted by `(End, Start, Key)`, `Late = false`), marks them fired so a repeated `Flush()` emits nothing, and leaves any earlier `Drain()` queue untouched.

### Failure Modes & Edge Cases

- **New late-starting partition:** A partition becomes tracked only on its first `Add` or `AdvanceWatermark`. Because the global watermark never retreats, if Partition 0 already pushed `WM` to `50` and Partition 1 later appears at `t = 5`, `WM` stays at `50` and Partition 1's `t = 5` event is treated as late or dead-lettered.
- **Boundary exclusivity:** A window `[0, 10)` fires when `WM >= 10` (not `9`) and cleans up when `WM >= 10 + AllowedLateness`. An event with `EventTime == 10` belongs to `[10, 20)`, not `[0, 10)`.
- **Invalid configuration and inputs:** `NewEngine` must return `ErrInvalidInput` when `AllowedLateness < 0`, `OutOfOrderBound < 0`, `Size <= 0` (tumbling/sliding), `Slide < 0` (sliding), `Gap <= 0` (session), or unknown `WindowKind`. `Add` and `AdvanceWatermark` must reject negative `EventTime`, `Partition`, or `ts` with `ErrInvalidInput`. Empty `Key` (`""`) is valid and must not error.
- **Concurrency:** All `Engine` methods acquire a mutex (`sync.Mutex`) so concurrent readers/writers never race under `go test -race`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 11-03
```

Open `work/11-03/streamproc.go` (package `streamproc`, Go stdlib only) and implement the exact public API:

```go
var (
	ErrNotImplemented = errors.New("TODO: not implemented")
	ErrInvalidInput   = errors.New("invalid input")
)

type WindowKind int

const (
	Tumbling WindowKind = iota
	Sliding
	Session
)

type Config struct {
	Kind            WindowKind
	Size            int64
	Slide           int64
	Gap             int64
	AllowedLateness int64
	OutOfOrderBound int64
}

type Event struct {
	Key       string
	Value     int64
	EventTime int64
	Partition int
}

type WindowResult struct {
	Key   string
	Start int64
	End   int64
	Sum   int64
	Count int64
	Late  bool
}

func NewEngine(cfg Config) (*Engine, error)
func (e *Engine) Add(ev Event) error
func (e *Engine) AdvanceWatermark(partition int, ts int64) error
func (e *Engine) Watermark() (int64, bool) // (0, false) before any partition tracked
func (e *Engine) Drain() []WindowResult   // returns and clears queued emissions
func (e *Engine) DeadLetters() []Event    // returns a copy without clearing
func (e *Engine) Flush() []WindowResult   // fires remaining unfired windows directly
```

Run the automated test suite and benchmark:

```bash
./learn test 11-03
./learn test 11-03 --solution
```

---

## 4. Further Reading

- Tyler Akidau et al., *The Dataflow Model: A Practical Approach to Balancing Correctness, Latency, and Cost in Massive-Scale, Unbounded, Out-of-Order Data Processing* (VLDB 2015).
- Kreps et al., *Kafka: A Distributed Messaging System for Log Processing* — [papers/kafka.md](../../../papers/kafka.md).
- Leslie Lamport, *Time, Clocks, and the Ordering of Events in a Distributed System* — [papers/lamport-clocks.md](../../../papers/lamport-clocks.md).
- Martin Kleppmann, *Designing Data-Intensive Applications*, Ch. 11 ("Stream Processing").
