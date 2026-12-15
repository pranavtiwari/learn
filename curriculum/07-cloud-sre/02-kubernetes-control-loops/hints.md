# Hints for 07-02: Kubernetes Control Loops & Production Manifests

## Level 1 — Level-Triggered, Not Event-Driven
Never act on "what changed"; always re-read desired state (the ReplicaSet/Deployment in the store) and actual state (pods owned via `OwnerName`), then compute the diff. That is what makes every reconcile idempotent and crash-safe. The workqueue item is only a hint (`namespace/name`); dedup it across queued *and* processing so a burst of events for one object costs one reconcile.

## Level 2 — Queue State Machine and Rollout Invariants
Keep four maps in `Queue`: `readyAt` (queued items + when), `seq` (FIFO order), `processing`, `failures`. `Add` returns early if the item is in `processing` or `readyAt`. `Get` scans for the smallest `seq` among items with `readyAt <= NowFunc()` — if none, return `("", false)` immediately. `AddRateLimited` computes `5ms << failures`, then increments failures; reschedule if queued, stash a pending requeue if processing (applied by `Done`). `Forget` zeroes failures and makes a queued item ready now, but must not clear `processing`. For rollout: ceiling = `Replicas+MaxSurge` total pods, floor = `Replicas-MaxUnavailable` ready pods; scale the new ReplicaSet up first, then scale old ones down only while ready-after-removal ≥ floor.

## Level 3 — Victim Selection and Edge Cases
Scale-down victims are deterministic: sort owned pods by name and delete from the *end* (highest names first) — the rollout floor check must account for whether that specific victim is Ready (deleting a not-ready pod doesn't reduce the ready count). ReplicaSet pod naming uses a per-ReplicaSet counter in the store (`nextPodSeq`), incremented past any existing names so deleted names are never reused. Watch the defaults: `MaxSurge==0 && MaxUnavailable==0` must become surge=1/unavailable=0 or a rollout stalls forever. For PDBs, check the selector *before* counting: an unselected or cross-namespace pod is evictable regardless of `MinAvailable`.
