# Lesson 14-03: Experimentation & A/B Testing Evaluator (Power, Peeking & p-Values)

**Track:** `14-numerical-quant` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min

> Reference: prerequisite `14-01` (floating-point stability) — stable mean/variance matter when metric values carry large offsets.

---

## 1. Why This Matters
A/B tests drive ship/no-ship decisions at scale (Google, Microsoft, Netflix), but the statistics are easy to get wrong:
- **Underpowered tests** miss real effects; an effect you cannot detect is indistinguishable from no effect.
- **Peeking** — checking `p < 0.05` daily and stopping on the first hit — inflates the false-positive (Type I) rate far above 5%. With repeated looks the nominal 1.96 threshold crosses by chance alone.
- **Sample Ratio Mismatch (SRM)** — traffic splits 60/40 instead of 50/50 — signals a broken randomizer, logging bug, or bot filter; every downstream metric is then untrustworthy.
- **Noisy metrics** (revenue per user!) waste experiment weeks that variance reduction (CUPED) could have halved.

This lesson builds the evaluator primitives behind a trustworthy experimentation platform, from scratch in stdlib Python: power sizing, Welch's t-test and proportion z-test, SRM chi-square, CUPED, and sequential (O'Brien–Fleming) boundaries — including the incomplete beta/gamma functions scipy would normally provide.

---

## 2. Core Mental Model

### Power, alpha, and MDE (minimum detectable effect)
For a continuous metric with per-user stddev `sigma`, a two-sided test at level `alpha` with power `1-beta` needs, per group:

```
n = ceil( 2 * sigma^2 * (z_{1-alpha/2} + z_{power})^2 / MDE^2 )
```

Halving the MDE quadruples `n`; raising power from 0.8 to 0.9 is far cheaper than halving the MDE. For proportions (`p1 -> p2 = p1 + MDE`, `pbar = (p1+p2)/2`):

```
n = ceil( ( z_{1-alpha/2}*sqrt(2*pbar*(1-pbar)) + z_power*sqrt(p1(1-p1)+p2(1-p2)) )^2 / MDE^2 )
```

Use `statistics.NormalDist().inv_cdf(...)` for quantiles and `math.erf` for `Phi(x) = 0.5*(1+erf(x/sqrt(2)))`.

### Peeking inflates alpha — spend it instead
A fixed-horizon test promises `P(false positive) = alpha` only if you look **once**, at the planned end. Checking repeatedly at the naive `|z| > 1.96` boundary spends that alpha many times over:

```text
naive peeking (stop at first |z| > 1.96): ------^ crosses by chance early
                                          t=0.1  0.25   0.5    1.0
OBF boundary z_{1-a/2}/sqrt(t):            \        |      |     /
   t=0.25 -> 3.92,  t=0.5 -> 2.77,  t=1.0 -> 1.96  (alpha spent mostly at end)
alpha inflation: 1 look ~5%  ->  daily looks for weeks >> 5% false positives
```

O'Brien–Fleming (OBF) *alpha-spending*: demand overwhelming evidence early (`z_crit(t) = z_{1-alpha/2}/sqrt(t)` at information fraction `t`, e.g. 3.92 at `t=0.25`), relaxing to the usual 1.96 only at the final look. Overall Type I error stays ≈ alpha while genuinely huge effects can still stop early.

### Welch vs pooled tests
- **Welch's t-test** (default here): unequal variances allowed. `t = (mean_a - mean_b)/sqrt(va/na + vb/nb)` with Welch–Satterthwaite df; two-sided `p = I_{df/(df+t^2)}(df/2, 1/2)` via the regularized incomplete beta. Use it for revenue/continuous metrics — treatment often changes variance too.
- **Pooled proportion z-test**: under H0 both arms share one rate, so pool successes/trials for the SE; `p = 2*(1-Phi(|z|))`. Use it for conversion/binary metrics with large counts.

### CUPED variance reduction
If a pre-experiment covariate `x` (e.g. prior-period activity) predicts the outcome `y`, adjust `y_adj = y - theta*(x - mean(x))` with `theta = Cov(y,x)/Var(x)`. The adjustment is mean-preserving and removes the predictable share of variance: `Var(y_adj) = (1-rho^2)*Var(y)`. It never uses post-treatment data (that would bias the effect).

### SRM check first
Compare observed arm counts to expected split proportions with a chi-square goodness-of-fit test: `chi2 = sum((o-e)^2/e)`, `e = N*p`, upper-tail `p = Q(df/2, chi2/2)` (regularized upper incomplete gamma), `df = k-1`. A tiny SRM p-value (use a strict threshold like 0.001 — you run this on *every* experiment) means: stop, fix the randomizer/logging, rerun. Never "correct" SRM by trimming users.

Edge cases to honor: sample variance uses ddof=1 (n>=2 required); proportions must land in (0,1); SRM proportions must sum to 1 within 1e-6; information fractions lie in (0,1].

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 14-03
```

Open `work/14-03/abtest.py` and implement (stdlib only; implement incomplete beta/gamma yourself with `math.lgamma` — no scipy):

1. `normal_cdf(x) -> float` via `math.erf`; `z_critical(alpha, two_sided=True) -> float` via `statistics.NormalDist().inv_cdf(1-alpha/2)` (or `1-alpha` one-sided). Validate `0<alpha<1`.
2. `required_sample_size_continuous(sigma, mde, alpha=0.05, power=0.8) -> int` and `required_sample_size_proportions(p_baseline, mde, alpha=0.05, power=0.8) -> int` — per-group `ceil(...)` formulas above; validate `sigma, mde > 0`, `0<p1,p2<1`, `0<alpha,power<1`.
3. `@dataclass(frozen=True) TTestResult(t_statistic, df, p_value)` and `welch_t_test(a, b) -> TTestResult` — Welch t & Satterthwaite df, two-sided p via regularized incomplete beta (continued fraction). `ValueError` if either n < 2.
4. `@dataclass(frozen=True) ZTestResult(z_statistic, p_value)` and `two_proportion_z_test(successes_a, trials_a, successes_b, trials_b) -> ZTestResult` — pooled SE, `p = 2*(1-Phi(|z|))`; validate counts.
5. `@dataclass(frozen=True) SRMResult(chi_square, df, p_value)` and `srm_check(observed, expected_proportions) -> SRMResult` — chi-square upper tail via regularized upper incomplete gamma (series/continued fraction). Validate equal lengths >= 2, proportions sum to 1 (tol 1e-6), total > 0.
6. `cuped_theta(outcome, covariate) -> float` (= sample cov/var) and `cuped_adjust(outcome, covariate, theta=None) -> list[float]` — `y - theta*(x - mean(x))`; compute theta if `None`. Validate equal lengths >= 2 and covariate variance > 0.
7. `obrien_fleming_boundary(alpha, t) -> float` (= `z_{1-alpha/2}/sqrt(t)`) and `sequential_has_stopped(z_statistics, information_fractions, alpha=0.05) -> bool` — True if any `|z_k|` exceeds its boundary. Validate equal non-empty lengths and fractions in (0,1].

Run the automated test suite:
```bash
./learn test 14-03
```

---

## 4. Further Reading
- Kohavi, Tang, Xu, *Trustworthy Online Controlled Experiments* (Cambridge University Press, 2020) — the industry reference on experimentation platforms, SRM, and sequential testing.
- Deng et al., *Improving the Sensitivity of Online Controlled Experiments by Utilizing Pre-Experiment Data* (WSDM 2013) — the CUPED paper.
- O'Brien & Fleming, *A Multiple Testing Procedure for Clinical Trials* (Biometrics, 1979) — the original alpha-spending boundary.
- Numerical Recipes §6.2/6.4 — continued-fraction incomplete beta (`betacf`) and incomplete gamma (`gser`/`gcf`) algorithms used here.
