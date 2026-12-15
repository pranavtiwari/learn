# Lesson 13-01: Deterministic Simulation Testing (Seeded Fault-Injecting Network & Clock)

**Track:** `13-simulation-verification` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 105 min

> Prerequisites: [06-02 Logical & Vector Clocks](../../../06-distributed-systems/02-logical-vector-clocks/README.md), [06-05 Raft Consensus](../../../06-distributed-systems/05-raft-consensus/README.md) — this harness is how you would stress-test that Raft.

---

## 1. Why This Matters

Distributed bugs are timing bugs: a lost broadcast here, a partition there, a node restarting mid-write. Against real sockets and wall clocks they appear once in a thousand runs and vanish when you attach a debugger. **Deterministic Simulation Testing (DST)** — the technique behind FoundationDB's famous simulation testing and Microsoft's deterministic testing frameworks — removes both sources of nondeterminism:

- **Virtual time instead of wall time.** The system under test runs on integer ticks under your control. Years of failure schedules execute in seconds, and "delivered at tick 41" is an exact, assertable fact.
- **One seeded PRNG instead of ambient randomness.** Every coin flip — packet drop, duplicate, latency jitter — is drawn from a single `*rand.Rand` created from one 64-bit seed. A failing run is reproduced *exactly* by re-running the same seed, forever. The seed becomes a bug report: "seed 42 diverges," not "it flaked on Tuesday."

You will build a single-process discrete-event simulator (virtual clock + fault-injecting network + crash injection), then use it against a tiny leader-replicated log to *discover* a planted lost-broadcast bug (`DropFirstBroadcast`), verify logs diverge, and verify the fix path (`BroadcastAll`) reconverges — all deterministically.

---

## 2. Core Mental Model

```text
                    one seed ──► *rand.Rand (the ONLY source of randomness)
                                        │
  ┌──────────── Sim ────────────┐       │ draws: latency → drop → duplicate
  │  Clock (virtual ticks)      │       ▼
  │  Network (fault injector)   │   Send(from,to,payload)
  └──────┬───────────────┬──────┘        │  seq++, SentAt=now
         │ Tick()        │ Tick()        ├─ drop roll ──► Dropped++ (never queued)
         ▼               ▼               ├─ dup roll  ──► queue extra copy, Duplicated++
   clock.Advance(1)  network.now++       └─► queued with DeliverAt = now + latency
                         │
                         ▼  snapshot due msgs (DeliverAt <= now), sort by Seq
              ┌── partition? (checked NOW, at delivery) ──► PartitionDropped++
              ├── no handler registered? ──► silently discarded (not Delivered)
              └── else handler(from, payload); Delivered++
                         │  sends made inside handlers queue for the NEXT tick
                         ▼
                    next Tick()
```

**Virtual time (`Clock`).** Integer ticks only — no `time.Now()` anywhere. `Advance(delta)` treats a negative delta as 0; `Set(t)` moves only forward (backward is a no-op). The clock is monotonic by construction, like the logical clocks from 06-02.

**One seeded stream (`Sim`/`Network`).** `NewSim(seed)` creates one `rand.New(rand.NewSource(seed))` shared by the `Sim` and its `Network`. `Sim.Tick()` advances the clock and the network in lockstep; `Sim.Run(ticks)` loops (`ticks <= 0` is a no-op). Network tuning fields (`MinLatency`, `MaxLatency`, `DropProb`, `DupProb`) are exported, clamped at send time (latency ≥ 0, probabilities to `[0,1]`; `MaxLatency < MinLatency` collapses to exactly `MinLatency`), and readable via `Sim.Seed()` / `Sim.RNG()` — never draw from `RNG()` outside the sim or reproducibility is gone.

**Fault knobs.** Each `Send` (payload is copied) draws, in fixed order: latency in `[min,max]`, a drop roll (`DropProb` → `Dropped++`, never queued), then a duplicate roll (`DupProb` → one extra queued copy, `Duplicated++`, same `DeliverAt`). `Partition(groups)` assigns group numbers (unlisted = group 0); membership is enforced **at delivery time**, so a message sent before a partition but due during it is dropped (`PartitionDropped++`). `Heal()` clears all groups. A `CrashableNode` drops everything its handler receives while crashed (the network still counts those as `Delivered` — the drop is node-internal) and resumes on `Restart()`.

**Snapshot tick semantics.** `Network.Tick()` first swaps out all due messages, *then* runs handlers. Messages sent by handlers (even with latency 0) wait for the next tick — no same-tick infinite loops, and delivery order within a tick is `Seq` order.

**System under test (`LogCluster`).** A leader (`leaderID`) replicates an append-only log to followers over the sim. Wire format per broadcast: `"<index>:<entry>"`. Followers accept only the leader's payloads, dedupe/replace by index, and buffer out-of-order indexes until gaps fill — so jitter, duplicates, and `BroadcastAll()` replays converge idempotently. `Append` writes locally then broadcasts to all others (in cluster order). `LogsEqual()` compares every replica. The planted bug: setting `DropFirstBroadcast = true` makes the next `Append` write locally but skip its broadcast exactly once (flag auto-clears; `BroadcastAll` ignores it) — diverge, detect with `LogsEqual()`, heal with `BroadcastAll()`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 13-01
```

Open `work/13-01/dst.go` and implement:

1. `Clock`: `NewClock()`, `Now()`, `Advance(delta)` (negative = no-op), `Set(t)` (forward-only).
2. `Network`: `NewNetwork(rng, minLatency, maxLatency, dropProb, dupProb)` (nil rng → deterministic seed-1 fallback), `Register(node, handler)`, `Send(from, to, payload)`, `Tick()` (snapshot + Seq order + delivery-time partition check), `Now()`, `Partition(groups)` (store a copy), `Heal()`, `InSameGroup(a, b)`, `Stats()`, `Pending()`.
3. `Sim`: `NewSim(seed)` (one RNG shared with its Network; defaults latency 1..3, drop/dup 0), `Tick()`, `Run(ticks)`, `Now()`, `Seed()`, `RNG()`.
4. `CrashableNode`: `NewCrashableNode(id)`, `WrapHandler(h)`, `Crash()`, `Restart()`, `IsCrashed()`, and `Network.RegisterCrashable(node)` (reads `Crashed`/`Handler` at delivery time).
5. `LogCluster`: `NewLogCluster(sim, nodeIDs, leaderID)`, `Append(entry)` (incl. the once-only `DropFirstBroadcast` planted bug), `BroadcastAll()`, `Node(id)`, `LogsEqual()` — with the `"<index>:<entry>"` wire format, leader-only acceptance, index dedupe, and out-of-order buffering.

Run the automated test suite and benchmarks:

```bash
./learn test 13-01
./learn bench 13-01
```

The suite proves the DST contract: identical seeds give identical delivered sequences *and identical `Stats`*; exact latency (nothing at tick 4, delivery at tick 5 with latency 5); partition drops only cross-group traffic and only at delivery; duplicates crash-free; crashed nodes drop then resume; and the planted bug is discovered (`LogsEqual() == false`) and verified fixed (heal + `BroadcastAll` → equal) — reproducibly from seed alone.

---

## 4. Further Reading

- FoundationDB's deterministic simulation testing: the "Simulation" chapters of its architecture/design documentation and engineering talks (Will Wilson et al.) — the canonical DST system, credited with finding bugs in nearly every release.
- Microsoft's deterministic simulation / DST work for distributed systems (e.g., the Calcaterra et al. line of work on deterministic testing of Azure-scale systems, and the Coyote testing framework) — systematic exploration of schedules from one seed.
- Jepsen (Kyle Kingsbury) — the adversarial, *real-cluster* counterpart: Jepsen finds consistency bugs in production deployments, DST finds them in simulation before deployment; compare their trade-offs.
- [06-05 Raft Consensus](../../../06-distributed-systems/05-raft-consensus/README.md) — run that deterministic Raft state machine on this harness to explore partitions and crash-recovery beyond unit tests.
