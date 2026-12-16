# Hints for 20-06: Agentic Eval Harnesses, Code Review Automation & Cost/Quality Governance

## Level 1 — Separate Reliability Metrics, Diff Auditing, and Routing Policies

This unit combines three independent governance gates:
1. **Multi-trial evals (`pass_at_k`, `pass_power_k`, `evaluate_trials`, `compare_runs`)** measure both *best-of-k capability* and *all-of-k consistency* alongside latency percentiles and cost.
2. **Diff-scoped review (`audit_agent_diff`)** inspects only changed lines/paths against four high-severity failure modes: weakened tests, hallucinated imports, hardcoded secrets, and out-of-scope edits.
3. **Model routing (`route_task`)** pairs task phase + complexity with cost-effective tiers while enforcing budget caps safely.

## Level 2 — Combinatorial Formulas, Diff Patterns & Budget Fallback

- Use `math.comb` for both metrics:
  - `pass@k = 1.0 - math.comb(n - c, k) / math.comb(n, k)` (returns `1.0` when `n - c < k`).
  - `pass^k = math.comb(c, k) / math.comb(n, k)` (returns `0.0` when `c < k`).
- In `audit_agent_diff`, flag `WEAKENED_TEST` when `justification` is empty AND either a skip decorator/call is added OR `removed_assertions > added_assertions`. For `symbol_table`, flag both unknown modules and unknown imported symbols from known modules.
- In `route_task`, first determine base tier (`PLANNING`/`DIAGNOSIS` use `FRONTIER` for `complexity >= 7` else `STANDARD`; `EXECUTION`/`VERIFICATION` use `LIGHT <= 3`, `STANDARD <= 7`, `FRONTIER >= 8`), apply `+1` tier escalation on `prior_failures >= 1`, and if cost exceeds `remaining_budget_usd`, only fall back to a cheaper tier whose `max_complexity >= request.complexity`.

## Level 3 — Subtle Edge Cases & Comparison Pitfalls

```python
# Safe baseline ratio in compare_runs when baseline cost or p95 is 0.0:
ratio = 1.0 if candidate == 0.0 else math.inf  # when baseline == 0.0
```

Watch out for three subtle pitfalls:
1. Validate `(task_id, trial_index)` uniqueness and `len(group) >= k` inside `evaluate_trials`, and check `0.0 <= q <= 100.0` in `percentile`.
2. In `audit_agent_diff`, handle `from mod import a, b as alias` by stripping ` as ...` before checking `symbol_table[mod]`, and avoid flagging placeholder values like `"changeme"` or `os.environ[...]` lookups as secrets.
3. Never silently downgrade a `complexity=9` task to `LIGHT` or `STANDARD` when budget is tight — raise `BudgetExhaustedError` if no tier with `max_complexity >= request.complexity` fits `remaining_budget_usd`.
