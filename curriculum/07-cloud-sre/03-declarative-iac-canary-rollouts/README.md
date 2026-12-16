# Lesson 07-03: Declarative IaC Diff/Apply & Canary Rollouts

**Track:** `07-cloud-sre` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

Imperative provisioning scripts (`create-vpc.sh`, `deploy.sh`) fail catastrophically on the second run: if step 4 of 7 crashes due to a cloud quota error, re-running the script throws "resource already exists" errors, leaves orphaned infrastructure behind, and cannot detect when an engineer hot-edited a firewall rule in the web console. Likewise, pushing a new service binary to 100% of production pods in one shot turns a subtle memory leak or schema bug into a total outage.

Production cloud platforms solve these two problems with **declarative control loops**:
1. **State-graph Infrastructure-as-Code (Terraform, Pulumi, Crossplane):** Separate *what should exist* (`desired []ResourceSpec`) from *what exists* (persisted state reconciled against live `Provider.Read()`), compute a dependency-safe **DAG diff** (`Create`, `Update`, `Replace`, `Destroy`, `Noop`), and serialize mutations behind a **state lock**.
2. **Progressive Canary Delivery (Argo Rollouts, Spinnaker, Flagger):** Shift production traffic in explicit stages (`5% -> 25% -> 100%`) while continuously gating progression on Service Level Objectives (error rate and p99 latency), rolling back to `0%` the instant a threshold is breached.

Building both engines from first principles strips away YAML syntax and reveals the graph algorithms, concurrency locks, and partial-failure invariants that keep automated infrastructure safe.

---

## 2. Core Mental Model

### 2.1 Dependency Graphs, Topological Ordering, and Diff Actions

Every `ResourceSpec` declares `DependsOn` edges. Before planning any change, validate the graph with Kahn's algorithm (deterministic lexicographical tie-breaking):
- Reject duplicate `ResourceSpec.ID`s, unknown `DependsOn` targets, and dependency cycles (`ErrCycleDetected`).
- **Forward topological order** applies dependencies *before* dependents (`vpc -> subnet -> app`).
- **Reverse topological order** destroys dependents *before* dependencies (`app -> subnet -> vpc`).

Comparing each resource across three truths—**desired spec**, **persisted state**, and **live `provider.Read(id)`**—yields five distinct `Action` transitions:

| Tracked in State? | Exists Live? | Attrs Match Desired? | Immutable Key Changed? | Planned `Action` |
|---|---|---|---|---|
| No | — | — | — | `ActionCreate` |
| Yes | No (deleted out-of-band) | — | — | `ActionCreate` |
| Yes | Yes | Yes | — | `ActionNoop` |
| Yes | Yes | No | No | `ActionUpdate` |
| Yes | Yes | No | Yes | `ActionReplace` (`Delete` then `Create`) |
| Yes (absent from `desired`) | — | — | — | `ActionDestroy` |

Notice a critical ordering hazard when `Destroy` and `Replace` appear in the same plan:

```text
Old state:  vpc ──► subnet ──► app
New config: vpc (mutable tag changed) ──► subnet (immutable CIDR changed!)   [app removed]

Wrong order:  REPLACE subnet (tries to delete subnet while app still attached!) -> FAIL
Safe order:   1. DESTROY app   (reverse topo of removed resources)
              2. UPDATE  vpc   (forward topo of desired resources)
              3. REPLACE subnet (DELETE subnet, then CREATE subnet)
```

Running removed-resource `ActionDestroy` steps in reverse topological order **before** forward-ordered `Create`/`Update`/`Replace` steps prevents a `Replace` on a dependency from breaking or deleting beneath a resource slated for destruction.

### 2.2 Drift Detection, State Locking, and Mid-Apply Failure

- **Drift Detection (`DetectDrift`):** Iterate over persisted state, call `provider.Read(id)`, and flag any resource where `!exists` (out-of-band deletion) or `!maps.Equal(live, tracked.attrs)` (manual console edit). Return sorted drifted IDs.
- **State Locking (`ErrStateLocked`):** Acquire an exclusive atomic lock (`e.locked.CompareAndSwap(false, true)`) at the start of `Apply`, always releasing it via `defer`. Concurrent `Apply` calls fail fast with `ErrStateLocked` instead of interleaving conflicting cloud API mutations.
- **Incremental State Persistence:** Never wait until all steps finish to update `e.state`. Persist each resource immediately after its `Provider` call succeeds (`Create`, `Update`, `Delete`, `Noop`)—and during `ActionReplace`, delete from `e.state` right after `provider.Delete` succeeds, before calling `provider.Create`! That way, if step 3 fails mid-apply, steps 1 and 2 are already recorded in state (so retrying `Apply` sees `ActionNoop` for them instead of re-creating duplicates).

### 2.3 Progressive Canary State Machine

A `CanaryController` advances traffic along `stages` (e.g., `[5, 25, 100]`) starting at index `0` (`CanaryActive`):

```text
                 metrics within SLO
  [stage 0: ACTIVE] ───────────────► advance idx ──► last stage? ──yes──► [PROMOTED (sticky)]
         │
         │ ErrorRate > MaxErrorRate OR P99LatencyMs > MaxP99Ms
         ▼
  [ROLLED_BACK: 0% (sticky)]
```

Both `CanaryPromoted` and `CanaryRolledBack` are **sticky terminal states**: once a rollout promotes or rolls back, subsequent `Evaluate` calls keep returning `(lastStage, CanaryPromoted)` or `(0, CanaryRolledBack)` regardless of later metric fluctuations.

### 2.4 Failure Modes & Edge Cases

- **Empty string vs. absent key on `ImmutableKeys`:** When checking whether an immutable attribute changed, compare both presence and value (`oldOk != newOk || oldVal != newVal`). Transitioning `{"zone": ""}` to `{}` *must* trigger `ActionReplace`, not `ActionUpdate`!
- **Accepting drift via `ActionNoop`:** If live infrastructure drifted (`replicas: "99"`) and the operator updates `desired` to match live (`replicas: "99"`), `Plan` emits `ActionNoop` because live already matches desired. `Apply` must still refresh `e.state[id]` on `ActionNoop` so subsequent `DetectDrift()` calls do not report phantom drift against stale state.
- **Spec slice/map aliasing:** Always clone `Attrs`, `DependsOn`, and `ImmutableKeys` when storing into `e.state` or passing to `provider` so caller mutations cannot corrupt internal state.
- **Empty `stages` slice:** `NewCanaryController(nil, slo)` should default cleanly to `[]int{100}`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 07-03
```

Open `work/07-03/iac.go` and implement:

1. **`NewEngine(provider Provider) *Engine`** — initializes state storage and synchronization.
2. **`(e *Engine) DetectDrift() ([]string, error)`** — compares persisted state against `provider.Read(id)` and returns sorted IDs of missing or modified live resources.
3. **`(e *Engine) Plan(desired []ResourceSpec) ([]PlanStep, error)`** — validates uniqueness, `DependsOn` existence, and cycle freedom (`ErrCycleDetected`), emits `ActionDestroy` steps for removed resources in reverse topological order, then inspects live provider state for desired resources in forward topological order (`ActionCreate`, `ActionNoop`, `ActionUpdate`, `ActionReplace`).
4. **`(e *Engine) Apply(desired []ResourceSpec) ([]PlanStep, error)`** — acquires atomic lock (`ErrStateLocked` if held), runs `Plan`, executes mutations via `provider`, persists state incrementally after every succeeded operation (including `Delete` half of `ActionReplace` and `ActionNoop` state sync), returns partial `applied` steps + error on failure, and always releases the lock.
5. **`NewCanaryController(stages []int, slo SLOThreshold) *CanaryController`** & **`(c *CanaryController) Evaluate(m CanaryMetrics) (int, CanaryState)`** — advances through `stages` while within `slo`, promotes at the final stage (`CanaryPromoted`), rolls back immediately to `0` on SLO breach (`CanaryRolledBack`), and preserves terminal states.

Run the automated test suite:
```bash
./learn test 07-03
```

---

## 4. Further Reading

- HashiCorp Terraform Internals: *Resource Graph, State Locking, and Plan/Apply Lifecycle*.
- Argo Rollouts Documentation: *Progressive Delivery, Traffic Shaping, and AnalysisTemplates*.
- Beyer et al., *Site Reliability Engineering*, Chapter 8 (Release Engineering) & Chapter 4 (Service Level Objectives).
