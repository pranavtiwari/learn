# Lesson 20-06: Agentic Eval Harnesses, Code Review Automation & Cost/Quality Governance

**Track:** `20-agentic-coding` | **Difficulty:** L4 (Staff / Principal) | **Language:** Python | **Est. Time:** 105 min
**Prerequisites:** 20-04, 20-05, 09-06

> Reference: self-contained evaluation harness, diff auditor, and budget-aware
> model router using Python 3.9+ stdlib only. Patterns apply across coding
> agent stacks (Claude Code, Cursor, Codex, Antigravity).

---

## 1. Why This Matters

A single lucky green run proves almost nothing about an autonomous coding
agent. Because LLM sampling and tool interactions are stochastic, an agent that
passes 1 out of 5 trials looks impressive under cherry-picked demos (`pass@5` is
high) yet fails 80% of production tickets (`pass@1 = 0.20`). Conversely, an
agent refactored to save tokens might quietly delete failing assertions, import
non-existent helper functions, hardcode an API token, or touch out-of-scope
infrastructure files to make tests pass.

At scale, teams govern coding agents — such as **Antigravity**'s planner vs.
light/flash subagent routing, automated diff review gates, and CI eval suites —
through three quantitative control loops:

1. **Multi-trial capability vs. consistency evals:** Measure unbiased
   `pass@k` (can it succeed in $k$ attempts?), strict `pass^k` (does it succeed
   across *all* $k$ repeats?), cost, and p50/p95 latency, failing CI via
   `compare_runs` when quality drops or cost/latency spikes.
2. **Diff-scoped automated review (`audit_agent_diff`):** Catch high-severity
   agent pathologies directly in the patch diff before human reviewers spend
   time reading it.
3. **Planner/executor cost routing (`route_task`):** Route complex
   architectural planning and diagnosis to frontier models while delegating
   routine execution and verification to fast light/standard tiers under strict
   budget caps.

---

## 2. Core Mental Model

### 2.1 Governance Loop: Route -> Execute -> Audit -> Eval Gate

```text
  TaskRouteRequest (phase, complexity, budget, prior_failures)
     |
     v  route_task() ---> LIGHT / STANDARD / FRONTIER (or BudgetExhaustedError)
  Agent Run (N trials per task)
     |
     +--> FileDiffs ----> audit_agent_diff() --> weakened tests / fake imports /
     |                                            secrets / out-of-scope edits
     v
  TrialResults ---------> evaluate_trials() ---> pass@1, pass@k, pass^k, p50/p95
     |
     v
  compare_runs(baseline, candidate) ----------> PASS or regression violations
```

### 2.2 Combinatorial Reliability Metrics

Given $n$ independent trials for a task with $c$ passing trials ($0 \le c \le n$)
and sample size $k$ ($1 \le k \le n$):

$$\text{pass@}k = 1 - \frac{\binom{n - c}{k}}{\binom{n}{k}}, \qquad \text{pass}^{\wedge}k = \frac{\binom{c}{k}}{\binom{n}{k}}$$

- **`pass@k` (Chen et al., Codex):** Unbiased estimator of the probability that
  at least one of $k$ trials drawn without replacement succeeds. When
  $n - c < k$, every subset of size $k$ includes a pass, so $\text{pass@}k = 1.0$.
- **`pass^k` (Yao et al., $\tau$-bench):** Unbiased estimator of the probability
  that *all* $k$ trials drawn without replacement succeed — measuring strict
  production repeatability. When $c < k$, $\text{pass}^{\wedge}k = 0.0$. At $k = 1$,
  $\text{pass@}1 = \text{pass}^{\wedge}1 = c / n$.

| Metric | Question Answered | $n=5, c=3, k=2$ | CI Gate Role |
|---|---|---|---|
| `pass@1` | Single-shot expected success | $0.60$ | Primary user experience |
| `pass@k` | Capability ceiling with retries | $0.90$ | Retry / best-of-$k$ potential |
| `pass^k` | Consistency across $k$ runs | $0.30$ | Production reliability floor |

### 2.3 Worked Example: Eval Gate & Budget-Capped Routing

Suppose task `t1` passes `2/2` trials and `t2` passes `1/2` trials in baseline
(`k=2`). `t1` gets `pass@1=1.0`, `pass@2=1.0`, `pass^2=1.0`; `t2` gets
`pass@1=0.5`, `pass@2=1.0`, `pass^2=0.0`. Macro means are `mean_pass_at_1=0.75`,
`mean_pass_at_k=1.0`, `mean_pass_power_k=0.50`. If a candidate prompt change
causes `t2` to fail `0/2` and doubles cost, `compare_runs` flags
`regression:pass@1`, `regression:pass@k`, `regression:pass^k`, and `regression:cost`.

In routing, an `EXECUTION` task with `complexity=2` starts at `ModelTier.LIGHT`
($\$0.0005$/1k). After `prior_failures=1`, escalation targets `STANDARD`
($\$0.003$/1k). If `remaining_budget_usd` only covers `LIGHT` ($2\text{k}$ tokens
$= \$0.001 \le \$0.002$) and `LIGHT.max_complexity (3) >= 2`, `route_task`
downgrades safely to `LIGHT`. By contrast, a `PLANNING` task with `complexity=9`
cannot downgrade below `FRONTIER`, so insufficient budget raises
`BudgetExhaustedError`.

### 2.4 Complexity & Design Trade-offs

- **Exact `math.comb` vs. naive `1 - (1 - c/n)^k`:** Naive plug-in estimators are
  systematically biased for small $n$; exact `math.comb` stays $O(k)$ and
  unbiased.
- **Diff-scoped static checks vs. LLM-as-judge:** Regex/symbol-table checks in
  `audit_agent_diff` are $O(\text{lines})$, deterministic, and cheap enough to
  block bad diffs *before* running expensive LLM reviewers.

### 2.5 Failure Modes & Edge Cases

- **Trial validation:** Duplicate `(task_id, trial_index)` pairs, `trials=[]`,
  `len(group) < k`, negative tokens/cost/latency, or `NaN` values raise `ValueError`.
- **Zero baselines in `compare_runs`:** If `baseline.total_cost_usd == 0.0`,
  `cost_ratio` is `1.0` when candidate is `0.0` else `math.inf` (same for `p95`).
- **Test weakening vs. justified cleanup:** `audit_agent_diff` flags removed
  assertions (`removed > added`) or added `@unittest.skip` / `@pytest.mark.skip`
  / `.skipTest(` *only* when `justification.strip() == ""`.
- **Placeholder secrets vs. real keys:** Ignore obvious placeholders (`example`,
  `changeme`, `placeholder`, `dummy`, `your_`, `xxx`, `redacted`, `test_`) and
  `os.environ[...]` lookups; flag real token prefixes (`sk-...`, `AKIA...`,
  `ghp_...`, `-----BEGIN ... PRIVATE KEY-----`) and literal credential strings.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 20-06
```

Open `work/20-06/agent_eval.py`. Enums (`Severity`, `FindingKind`, `ModelTier`,
`TaskPhase`), `BudgetExhaustedError`, `DEFAULT_TIER_PROFILES`, and all frozen
dataclasses (`TrialResult`, `TaskEvalSummary`, `BenchmarkReport`,
`RegressionDelta`, `FileDiff`, `ReviewFinding`, `DiffAuditReport`, `TierProfile`,
`TaskRouteRequest`, `RoutingDecision`) are provided. Implement:

1. **`pass_at_k(n, c, k)`** & **`pass_power_k(n, c, k)`** — exact combinatorial estimators with strict bounds validation.
2. **`percentile(values, q)`** — linear-interpolated percentile for `q in [0.0, 100.0]`.
3. **`evaluate_trials(run_id, trials, *, k=1)`** & **`compare_runs(baseline, candidate, ...)`** — multi-trial aggregation and deterministic regression gating (`"regression:pass@1"`, `"regression:pass@k"`, `"regression:pass^k"`, `"regression:cost"`, `"regression:p95_latency"`).
4. **`audit_agent_diff(diffs, *, allowed_paths=None, symbol_table=None)`** — detect `OUT_OF_SCOPE_FILE`, `WEAKENED_TEST`, `HALLUCINATED_SYMBOL`, and `HARDCODED_SECRET` (`passed = high_count == 0`).
5. **`route_task(request, profiles=None)`** — phase/complexity tier selection, `+1` failure escalation, complexity-safe budget fallback, or `BudgetExhaustedError`.

Run the automated test suite:

```bash
./learn test 20-06
./learn test 20-06 --solution
```

---

## 4. Further Reading

- [The Tail at Scale](../../../papers/the-tail-at-scale.md) — why `p95` latency
  and multi-step variance dominate agent reliability.
- [Scaling Laws & Compute-Optimal LLMs](../../../papers/scaling-laws-chinchilla.md) —
  matching model capacity to task complexity for cost-optimal routing.
- [Observability Stack Guide](../../../guides/observability-stack.md) —
  instrumentation, percentile SLOs, and regression alerting.
- Chen et al., *Evaluating Large Language Models Trained on Code* (2021) &
  Yao et al., *$\tau$-bench: A Benchmark for Tool-Agent-User Interaction* (2024) —
  foundational definitions of unbiased `pass@k` and `pass^k`.
