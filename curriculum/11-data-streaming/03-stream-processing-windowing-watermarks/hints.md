# Hints for 11-03: Stream Processing: Event-Time Windowing & Watermarks

## Level 1 — Watermark Is a Minimum, Windows Keyed by Event Time

Track per partition `maxSeen`; partition watermark is `maxSeen - OutOfOrderBound` (raised by `AdvanceWatermark`). The global watermark is the minimum over tracked partitions and is monotonic — recompute it as a max of that minimum with the previous value. Assign windows purely from `EventTime` (never arrival order): tumbling by floor division, sliding by walking aligned starts backwards from `t` while `start+Size > t`, session by merging `[t, t+Gap)` intervals per key. Aggregate `Sum`/`Count` per `(key, start, end)`.

## Level 2 — Firing, Retention, and Late Paths

Separate three moments: firing (`WM >= End`), cleanup (`WM >= End+AllowedLateness`), and arrival. On every `Add`/`AdvanceWatermark`, first update watermarks, insert the event using the *current* watermark to classify it, then sweep: fire unfired windows with `End <= WM` in `(End, Start, Key)` order, then delete fired windows past cleanup. A late event into a retained fired window updates it and queues `Late=true` immediately; a late event creating a new window within lateness is emitted `Late=true` and marked fired; an event dead in *all* its windows goes to dead letters (sliding: per-window).

## Level 3 — Pitfalls

`Flush` fires unfired windows directly and must not re-emit on a second call — mark them fired. Sessions that merge a fired window inherit fired state and emit the merged `Late=true` update; sessions merge on overlap *or touch*, so a bridging event can join two sessions into `[minStart, maxEnd)` with combined sums. Guard against watermark retreat when a new partition appears (clamp with the previous global value). Negative or zero configuration values are `ErrInvalidInput`, not panics; `Slide==0` defaults to `Size` only for sliding.
