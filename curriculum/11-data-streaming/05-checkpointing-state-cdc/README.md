# Lesson 11-05: Exactly-Once Checkpointing, State Backends & Change Data Capture (CDC)

**Track:** `11-data-streaming` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 105 min

> Reference: Chandy–Lamport snapshots and WAL tailing from Lessons 11-03 (watermarks) and 05-02 (write-ahead logs).

---

## 1. Why This Matters

- A stateful streaming operator that sums per key must survive worker crashes mid-stream without losing or double-counting a single record — this is Flink's checkpointing promise, and it is what makes streaming results trustworthy enough to bill on.
- The hard part is not saving state; it is saving a *consistent cut*: operator state and source offsets must describe the same instant, and the sink must never see an emission from a rolled-back computation.
- The second half — CDC — is the same idea at the storage layer: a database WAL is an ordered, durable record of insert/update/delete changes, and a downstream materialized view must replay it idempotently from a checkpointed LSN, even when the tail record was torn by a crash.

## 2. Core Mental Model

```text
 inputs (source partitions, durable log)        operator            sink
 ─────────────────────────────────────────────────────────────────────────
 in0:  r0 r1 ──╮
               ├──► align barriers ──► per-key sum/count ──► Output per record
 in1:  r0 ─────╯        │                     ▲
                        │ snapshot on         │ volatile state lost on Crash()
 barrier id=1 ──────────┘ barrier completion  │
                        ▼                     │
              ┌───────────────────┐  committed outputs + offsets (snapshot)
              │  StateBackend     │  Restore() reloads this cut; Replay redelivers
              │  snapshot.bin     │  log events past the cut, exactly once.
              └───────────────────┘
```

- **Barriers** are injected per input partition. The operator *aligns* them: when barrier `id` is pending, records arriving on an input that already delivered `id` are **buffered** (post-barrier), while records on inputs that have not delivered it yet are still **pre-barrier** and processed immediately.
- When all inputs deliver the same `id`, the operator takes the snapshot: aggregates, committed sink outputs, and per-input offsets (next offset to replay) *as of the pre-barrier records only*, persists them atomically, then releases buffered records in arrival order.
- **Crash** discards volatile aggregates and uncommitted sink emissions (transactional-sink rollback to the last snapshot's outputs). **Restore** reloads the snapshot and sets the dedup horizon to its offsets (send-side source counters reset to 0; the snapshot offsets are only the dedup horizon); **ReplayFromSource** re-delivers retained source-log events past the cut — including re-running an alignment that was in flight at crash time — regenerating exactly the lost emissions. Net effect: sink output after crash+restore is byte-identical to a no-crash run. Note `Crash()` rolls back to this instance's *in-memory* last snapshot, not a fresh backend load, so it assumes a single pipeline owner per backend — a snapshot completed by another instance over the same backend is only picked up at `Restore()`.
- **State backend durability:** `FileBackend` frames the snapshot as `magic || uint32 len || payload || CRC32(payload)`, writes it to a temp file in the target directory, fsyncs, renames over `snapshot.bin`, then fsyncs the directory. A crash mid-save leaves either the old or the new snapshot, never a torn one; a corrupt file (bad magic/length/CRC) is *rejected* on load, never silently used.
- **CDC WAL:** each `ChangeEvent` is framed `uint32 len || payload || CRC32(payload)` with payload `LSN u64 || op byte || value i64 || keyLen u32 || key`. **LSNs start at 1** and strictly increase along the WAL: `WriteWAL` rejects `LSN 0` and non-increasing sequences, plus any event whose encoded payload exceeds the 1 MiB record limit that `ReadWAL` enforces (instead of writing a record the reader would silently drop). Reading stops cleanly at the first truncated/corrupt/CRC-mismatching record (torn tail) and returns the valid prefix. The materialized view applies events in LSN order and is idempotent: any `LSN <= lastApplied` is skipped (`Apply` returns false), so replay after resume is safe.

### Failure Modes & Edge Cases

Barrier ids must strictly increase across completed barriers (stale, mismatched, or duplicate deliveries error, and rejected barriers are validated *before* entering the durable log, so they never poison crash/replay). If the snapshot save fails when a barrier completes, re-delivering the completing barrier (same id, already-seen input)—live or via `ReplayFromSource`—retries the save, and a second `ReplayFromSource` after a successful one is a safe no-op (already-seen pending barriers and buffered records are skipped). Any `Restore` error (load failure, snapshot offsets not matching the input count, asymmetric `Totals`/`Counts`) leaves the pipeline crashed; while crashed, sends, barriers, and replay return `ErrCrashed`. A fresh pipeline restored from a backend deduplicates records re-sent with offsets already inside the snapshot.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 11-05
```

Open `work/11-05/` and implement the `checkpointing` package (stdlib only, synchronous — no goroutines needed):

**Pipeline & state backend (`checkpointing.go`):**

```go
var ErrCrashed = errors.New("checkpointing: pipeline has crashed; call Restore")
var ErrCorruptData = errors.New("checkpointing: corrupt data")

type Output struct { Key string; Total int64; Count int64 }
type Snapshot struct {
    BarrierID uint64
    Totals, Counts map[string]int64
    Offsets []int64   // per-input next offset to replay, as of the cut
    Outputs []Output  // committed sink emissions as of the cut
}
type StateBackend interface {
    SaveSnapshot(*Snapshot) error
    LoadSnapshot() (*Snapshot, bool, error) // (nil,false,nil) if none exists
}
func NewFileBackend(dir string) *FileBackend // snapshot.bin inside dir, CRC + atomic rename
func NewPipeline(backend StateBackend, numInputs int) *Pipeline // nil backend = in-memory; numInputs<1 => 1
func (p *Pipeline) SendRecord(input int, key string, delta int64) error
func (p *Pipeline) InjectBarrier(input int, id uint64) error
func (p *Pipeline) Crash()                  // rollback to in-memory last snapshot (single owner per backend)
func (p *Pipeline) Restore() error          // reload snapshot; ANY error stays crashed
func (p *Pipeline) ReplayFromSource() error // re-deliver log events past the cut; idempotent after Restore
func (p *Pipeline) Outputs() []Output       // emission order; post-Crash = committed snapshot outputs
func (p *Pipeline) Totals() map[string]int64
func (p *Pipeline) Counts() map[string]int64
func (p *Pipeline) CommittedOffsets() []int64 // last completed snapshot's offsets, else zeros
func (p *Pipeline) LastCompletedBarrier() uint64
```

Semantics to honor: per-input offsets are assigned sequentially by `SendRecord` from a durable source log that survives `Crash`; records with offset below the restored snapshot's offset for that input are deduplicated, never double-applied. Snapshot capture happens *only* when a barrier completes on all inputs.

**CDC tailer (`cdc.go`):**

```go
type Op uint8 // OpInsert, OpUpdate, OpDelete (iota + 1)
func (o Op) String() string
type ChangeEvent struct { LSN uint64; Op Op; Key string; Value int64 } // LSNs start at 1, strictly increasing; Value ignored for Delete
func WriteWAL(path string, events []ChangeEvent) error  // validate op/key/LSN (start 1, increasing)/payload size; fsync
func ReadWAL(path string) ([]ChangeEvent, error)        // valid prefix; torn tail => stop, nil error
func NewMaterializedView() *MaterializedView
func (v *MaterializedView) Apply(ev ChangeEvent) bool   // false if LSN <= LastApplied (idempotent)
func (v *MaterializedView) Get(key string) (int64, bool)
func (v *MaterializedView) Len() int
func (v *MaterializedView) Snapshot() map[string]int64
func (v *MaterializedView) LastApplied() uint64
func (v *MaterializedView) SaveCheckpoint(path string) error // data + LSN, CRC-framed, atomic
func LoadCheckpoint(path string) (*MaterializedView, error) // missing => empty view; corrupt => error
func NewTailer(view *MaterializedView) *Tailer                // nil => empty view
func (t *Tailer) CatchUp(path string) (int, error)            // applies events with LSN > checkpointed LSN
func (t *Tailer) Checkpoint(path string) error
func (t *Tailer) View() *MaterializedView
func (t *Tailer) LastLSN() uint64
```

Run the automated test suite:

```bash
./learn test 11-05
```

The suite checks baseline output, crash-before-snapshot and crash-after-snapshot parity with a no-crash run, skewed-barrier cut contents, corrupt-snapshot rejection, CDC ordering, mid-WAL LSN resume, duplicate-replay idempotence, and torn-tail tolerance.

---

## 4. Further Reading

- Chandy & Lamport, "Distributed Snapshots: Determining Global States of Distributed Systems" (1985) — [papers/lamport-clocks.md](../../../papers/lamport-clocks.md).
- Apache Flink docs, "Checkpointing" and "State Backends" — barrier alignment, incremental snapshots, savepoints.
- Martin Kleppmann, *Designing Data-Intensive Applications*, Ch. 11 (stream processing) and Ch. 5 (replication/CDC log tailing).
- Sheehy & Smith, *Bitcask* (crash-safe append-only logs and CRC framing) — [papers/bitcask.md](../../../papers/bitcask.md); [papers/kafka.md](../../../papers/kafka.md).
