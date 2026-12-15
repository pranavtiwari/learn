# Hints for 13-01: Deterministic Simulation Testing

## Level 1 — One RNG, Virtual Time, Snapshot Ticks

- **Single source of randomness:** `NewSim(seed)` creates exactly one `rand.New(rand.NewSource(seed))` and hands that same pointer to the `Network`. Never use the global `rand.*` functions and never `time.Now()` — every draw (latency, drop, duplicate) comes from that one stream, in a fixed order per `Send`.
- **Virtual time is just counters:** `Clock.now`, `Sim` tick, and `Network.now` are plain `int64`s advanced by 1 per `Tick()`. `Advance(-x)` is a no-op and `Set(t)` only moves forward — monotonicity is enforced by refusing to go backwards, not by panicking.
- **Snapshot delivery:** `Network.Tick()` must partition the queue into *due* and *remaining* **before** running any handler, swap `remaining` back in as the live queue, and only then deliver. Handler-triggered sends land in the live queue and wait for the next tick — this is what stops latency-0 ping-pong loops from spinning forever inside one tick.

## Level 2 — Send Draws, Delivery-Time Partitions, and Stats

- **`Send` order of operations:** increment `seq` and `Stats.Sent`; copy the payload (callers may reuse their buffer); draw latency (`MinLatency + rng.Int63n(MaxLatency-MinLatency+1)`, or exactly `MinLatency` when `MaxLatency <= MinLatency`); then the drop roll — if dropped, `Dropped++` and return *without* the duplicate roll; otherwise queue, then the duplicate roll queues a second copy and bumps `Duplicated`. Clamp probabilities to `[0,1]` and latencies to `>= 0` at send time, since tests tune the exported fields directly.
- **Partition check happens at delivery, not send:** a message sent while healed but due during a partition must drop. So in `Tick`, for each due message (sorted stably by `Seq`): if `groups[from] != groups[to]` (missing nodes read as group 0) → `PartitionDropped++`, skip; else if no handler is registered for `to` → discard silently, *not* counted delivered; else call the handler and `Delivered++`.
- **Crash injection is node-internal:** the network delivers and counts `Delivered++`; the `CrashableNode` wrapper is what drops the payload while `Crashed`. `RegisterCrashable` should read `node.Handler`/`node.Crashed` at delivery time so a handler assigned after registration still works.

## Level 3 — LogCluster Wire Format and the Planted Bug

- **Encode position, not just entry:** broadcasts carry `"<index>:<entry>"` (split on the *first* `:` when decoding — entries may contain colons). Without the index, a `BroadcastAll` replay is indistinguishable from a legitimate repeated entry and followers would double-append.
- **Follower apply rule:** `idx < len(log)` → overwrite in place (dedupe/heal); `idx == len(log)` → append, then drain the pending buffer while the next index is buffered; `idx > len(log)` → buffer in `pending[node][idx]`. This makes reordered (latency jitter), duplicated, and replayed broadcasts all converge to the leader's log.
- **Planted bug semantics:** in `Append`, append locally first; if `DropFirstBroadcast` is set, clear it and return *without sending* — exactly once. `BroadcastAll` must ignore the flag. Iterate followers via the stored `order` slice, never Go map iteration, or two same-seed runs will send in different orders and diverge.
