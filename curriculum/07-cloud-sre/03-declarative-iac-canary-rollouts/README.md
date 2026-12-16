# Lesson 07-03: Declarative IaC Diff/Apply & Canary Rollouts

**Track:** `07-cloud-sre` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

Imperative deploy scripts (`create-vpc.sh`, `deploy.sh`) break on the second run: partial failures leave half-provisioned cloud resources, manual console edits cause invisible drift, and all-at-once rollouts blast 100% of users with a bad binary.

Modern infrastructure tooling solves this with two declarative control loops:
1. **State-Graph IaC (`Terraform` / `Pulumi`):** Compute a **DAG diff** (`Create`, `Update`, `Replace`, `Destroy`) between desired config and locked live state, detecting out-of-band drift first.
2. **Automated Canary Rollouts (`Argo Rollouts` / `Spinnaker`):** Shift traffic progressively (`5% -> 25% -> 100%`) and **auto-rollback** immediately if error rate or p99 latency breaches an SLO!

---

## 2. Core Mental Models

### Declarative Diff & Dependency Ordering
Given desired `[]ResourceSpec` and persisted `state` (refreshed from live `Provider.Read()`):
- **Cycle detection:** If `DependsOn` forms a cycle, return `ErrCycleDetected`.
- **Create / Update / Replace ordering:** Apply dependencies *before* dependents (**topological order**). If a resource's immutable field changed (`ImmutableKeys`), plan `ActionReplace` (`Destroy` then `Create`, or mark `ActionReplace`).
- **Destroy ordering:** Destroy dependents *before* their dependencies (**reverse topological order**)!
- **State Locking (`ErrStateLocked`):** Acquire an exclusive lock during `Apply()` so two concurrent engineers/CI jobs never corrupt state simultaneously.

### Progressive Canary Controller
Given traffic stages (e.g., `[]int{5, 25, 50, 100}`) and `SLOThreshold{MaxErrorRate, MaxP99Ms}`:
- Start at stage `0` (`CanaryActive`).
- On `Evaluate(m)`:
  - If `m.ErrorRate > slo.MaxErrorRate` OR `m.P99LatencyMs > slo.MaxP99Ms` → immediately roll back to `0%` traffic and set state **`CanaryRolledBack`**!
  - Otherwise advance one stage; when reaching the final stage (`100%`), transition to **`CanaryPromoted`**!

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 07-03
```

Open `work/07-03/iac.go` and implement:
1. `NewEngine(provider Provider) *Engine`:
   - `DetectDrift() ([]string, error)` — compare persisted state against `provider.Read(id)` for every tracked resource; return sorted IDs whose live attributes drifted or disappeared.
   - `Plan(desired []ResourceSpec) ([]PlanStep, error)` — validate DAG (return `ErrCycleDetected` on cycles), refresh/diff against state (`Create`, `Update`, `Replace`, `Destroy`, `Noop`), and return steps ordered safely (creates/updates/replaces in topological order; destroys in reverse topological order).
   - `Apply(desired []ResourceSpec) ([]PlanStep, error)` — acquire state lock (return `ErrStateLocked` if already locked), execute planned mutations against `provider`, update persisted state even if a later step fails, and release lock.
2. `NewCanaryController(stages []int, slo SLOThreshold) *CanaryController` & `Evaluate(m CanaryMetrics) (int, CanaryState)`.

Run the automated test suite:
```bash
./learn test 07-03
```

---

## 4. Further Reading
- HashiCorp Terraform Internals: *Resource Graph & State Locking*
- Argo Rollouts: *Progressive Delivery & AnalysisTemplates*
