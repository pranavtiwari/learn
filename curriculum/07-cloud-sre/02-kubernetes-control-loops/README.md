# Lesson 07-02: Kubernetes Control Loops & Production Manifests

**Track:** `07-cloud-sre` | **Difficulty:** L2 (Builder) | **Language:** Go | **Est. Time:** 90 min

> Prerequisite: 07-01 (containers). This lesson builds the controller that *runs* them: desired state in, actual state converged, forever.

---

## 1. Why This Matters

Kubernetes controllers are not event handlers. An **edge-triggered** design ("on pod delete, create a replacement") is fragile: miss one event — controller crashes, watch disconnects, API server restarts — and desired and actual state drift forever. Kubernetes instead uses **level-triggered** reconciliation: repeatedly *read the desired state, read the actual state, compute the diff, act*. Any missed event is repaired on the next pass, and running a reconcile twice is a no-op the second time (idempotent). That one idea is why a cluster self-heals.

You will build a miniature controller manager in Go over an in-memory store: a deduplicating rate-limited workqueue, a ReplicaSet controller, a Deployment rolling-update controller, readiness probes, and PodDisruptionBudgets (PDBs) that make voluntary drains (node upgrades, scale-downs) safe. These are the exact mechanisms behind `kubectl rollout`, safe `kubectl drain`, and crash-loop backoff in production.

---

## 2. Core Mental Model

### The reconcile loop

```text
 desired state (Deployment / ReplicaSet / PDB in store)
        |
        |  enqueue "namespace/name" (deduped)
        v
   +------------+   Get (ready)    +---------------------+
   | Workqueue  | ---------------> | Reconciler          |
   | dedup +    |                  | list actual, diff   |
   | backoff    | <--------------- | desired vs actual,  |
   +------------+   Done / Forget  | create/delete pods  |
        ^                         +----------+----------+
        |                                    |
        +------ re-list & converge <---------+
                                      v
                           actual Pods (owner refs)
```

The reconciler never trusts events; it re-reads the level (desired and actual) every pass, so duplicate or missed queue entries are harmless. Queue items are just *hints* naming the object to reconcile.

### Workqueue: dedup + backoff + non-blocking Get

- `Add(item)` is a no-op if the item is already **queued or processing** (dedup across both sets). `Done(item)` removes it from processing so it can be added again. `Len()` counts queued items only (ready + waiting), not processing.
- `AddRateLimited(item)` retries after `5ms * 2^failures` (failures counted before this call, exponent capped at 10), incrementing the failure count. If the item is already queued, its `readyAt` is rescheduled; if processing, the requeue takes effect on `Done`.
- `Get()` is **non-blocking**: it pops the earliest-enqueued item with `readyAt <= NowFunc()` and returns `("", false)` if none is ready — even if items are waiting out a backoff.
- `Forget(item)` resets the failure count to 0 and clears any backoff wait, but does **not** remove the item from processing (that is `Done`'s job). Forgetting an absent item is a no-op.
- `NowFunc func() time.Time` (default `time.Now`) is exported so tests drive a fake clock — never sleep in tests.

### ReplicaSet controller

Owned pods are those in the namespace with `OwnerName == rs.Name`, sorted by name. If `len(owned) < rs.Replicas`, create pods named `<rs>-<seq>` (`seq` from a per-ReplicaSet store counter starting at 1, skipping existing names) with `Labels` copied from `TemplateLabels`, `Revision = rs.Revision`, `Ready = false`. If there are extras, delete the **highest names first**, keeping the lowest. Missing ReplicaSet → error. A second reconcile changes nothing.

### Deployment rolling update (one step per call)

The new ReplicaSet is `<dep>-r<revision>` (created at 0 replicas with `TemplateLabels = SelectorLabels`); old ReplicaSets share the `<dep>-r` prefix. `MaxSurge`/`MaxUnavailable` of `0/0` default to surge 1, unavailable 0 (negatives clamp to 0), guaranteeing progress.

- **Surge ceiling:** total pods across all the Deployment's ReplicaSets never exceeds `Replicas + MaxSurge`. Scale the new ReplicaSet up only into that headroom.
- **Availability floor:** ready pods never drop below `Replicas - MaxUnavailable` (clamped at 0). Scale old ReplicaSets down one pod at a time — adjusting the ReplicaSet's `Replicas` field, then reconciling it — only while the ready count *after* removing the victim (the highest-named pod that ReplicaSet would delete) stays ≥ floor.

Repeat `RolloutDeployment` steps (marking new pods ready between steps, as probes would) until `IsRolloutComplete`: new ReplicaSet at desired, all old at 0. `DeploymentPods(store, dep)` lists pods owned by any of the Deployment's ReplicaSets.

### PDBs and readiness probes

- `CanEvictPod(store, pdb, pod)`: a pod in another namespace, or not matching the PDB selector (labels must be a superset of `SelectorLabels`; empty selector matches all), is **not governed → true**. Otherwise, with `healthy` = ready, selector-matching pods in the namespace, eviction is allowed iff `healthy-1 >= pdb.MinAvailable`. `EvictPod` errors on a missing pod or a blocked eviction, else deletes the pod. PDBs gate *voluntary* disruptions only — the node dying doesn't ask permission.
- `Pod.Ready` is the aggregate readiness flag the controllers count. `AllContainersReady(statuses)` derives it from probes: non-empty and every container `Ready`. Resource requests/limits are intentionally not modeled in this in-memory store; the readiness gate is the load-bearing behavior.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 07-02
```

Open `work/07-02/minictl.go` (package `minictl`, stdlib only) and implement:

1. **Types** `Pod`, `ReplicaSet`, `Deployment`, `PodDisruptionBudget`, `ContainerStatus` exactly as in the starter, plus `AllContainersReady([]ContainerStatus) bool` (non-empty ∧ all `Ready`).
2. **Store** (`NewStore`, mutex-guarded, keyed `ns/name`): `CreatePod` (error if exists), `GetPod`, `DeletePod`, `ListPods` (sorted by name), `PutReplicaSet`/`GetReplicaSet`/`ListReplicaSets`, `PutDeployment`/`GetDeployment`, `PutPDB`/`ListPDBs`, `UpdatePodReady`. Lists filter by namespace (`""` = all) and sort by name; returned label maps are copies.
3. **Queue**: `NewQueue`, `Add`, `AddRateLimited`, `Get`, `Done`, `Forget`, `Len`, `NumFailures` with the dedup/backoff/non-blocking semantics above.
4. **Controllers**: `ReconcileReplicaSet`, `RolloutDeployment`, `DeploymentPods`, `IsRolloutComplete`, `CanEvictPod`, `EvictPod` with the invariants above. Missing ReplicaSet/Deployment/pod on the operations documented is an error.

Run the automated test suite:

```bash
./learn test 07-02
```

Tests cover store CRUD/sorting, ReplicaSet scale-up/down idempotence, queue dedup/FIFO/backoff with a fake clock, a full rollout asserting surge/availability invariants at every step, PDB eviction boundaries, and readiness — plus `BenchmarkReconcileReplicaSet` and `BenchmarkQueueAddGet` (`./learn bench 07-02 --solution`).

---

## 4. Further Reading

- Kubernetes documentation — *Controllers and Operators* (the reconcile-loop concept) and *Deployments* (maxSurge/maxUnavailable).
- Kubernetes documentation — *PodDisruptionBudgets* (voluntary vs involuntary disruptions, `minAvailable`).
- Kubernetes documentation — *Configure Liveness, Readiness and Startup Probes*.
- client-go `workqueue` package concepts by name: `AddRateLimited`, `Forget`, `NumFailures`, exponential failure backoff.
