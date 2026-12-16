# Lesson 14-04: Monte Carlo Simulation, Variance Reduction & Tail-Risk Estimation

**Track:** `14-numerical-quant` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 75 min

> Reference: Glasserman, *Monte Carlo Methods in Financial Engineering* (Springer, 2003) — the standard text on variance reduction and rare-event simulation.

---

## 1. Why This Matters

Monte Carlo estimates an expectation by brute-force averaging, and its error shrinks only like $1/\sqrt{N}$: to halve the error you need **4×** the samples, to gain one decimal digit 100×. That brutal exponent is why production risk engines (option pricing, VaR, stress tests) cannot just "run more paths" — they use variance-reduction techniques that make each simulated path carry far more information. The same mathematics decides whether a $10^{-3}$ tail probability is measurable at all: with naive sampling a 4000-path run of $P(X>3)$ for a standard normal typically sees a handful of hits and returns noise, while a well-tilted importance sampler nails it to within a few percent.

---

## 2. Core Mental Model

### The $1/\sqrt{N}$ Law

For i.i.d. samples with mean $\mu$ and standard deviation $\sigma$, the sample mean has standard error $\text{SE} = \sigma/\sqrt{N}$. Doubling accuracy costs 4× the work — always:

```text
standard error (log scale)
  ^
  |  *
  |     *
  |        *            <- SE ~ 1/sqrt(N): straight line on log-log axes
  |           *
  |              *
  |                 *
  |                    *
  +------------------------------------> N
    10x samples    100x samples
    SE / 3.16      SE / 10     (each 10x of N buys only ~3.16x accuracy)
```

Variance reduction attacks $\sigma$, not $N$: techniques below routinely cut SE by 3–10× at equal sample count — worth 10–100× more naive samples.

### Antithetic Variates: Pair $u$ with $1-u$

If the payoff is monotone in a uniform $u$, then $f(u)$ and $f(1-u)$ are strongly negatively correlated, and their average is far less variable than either alone. Extreme case: identity payoff $f(u)=u$ gives pair average exactly $0.5$ — zero variance. **When it wins:** any monotone payoff driven by uniforms. **When it loses:** symmetric payoffs like $(u-\tfrac12)^2$, where the pair is positively correlated.

### Control Variates: Subtract Something You Know

Pick a control $c(x)$ correlated with the payoff $y(x)$ whose mean $E[c]$ is known analytically. Sample both from the same draw and use the adjusted sample $y - \beta(c - E[c])$ with the optimal $\beta = \text{Cov}(y,c)/\text{Var}(c)$ estimated from the samples. The adjustment has mean zero, so it cannot bias the estimate — but if your "known" mean is wrong, it silently does. **When it wins:** you have a cheap, strongly correlated companion (e.g. a geometric-average Asian option pricing a similar arithmetic one, or $x$ itself when pricing $3x$).

### Stratified Sampling: Force Even Coverage

Split $[0,1)$ into $S$ equal strata and draw a fixed number of samples inside each: stratum $s$ uses $u = (s + \text{rand})/S$. The estimate is the mean of stratum means; the SE pools *within*-stratum variance, $\sqrt{\sum_s \text{var}_s/n_s}/S$. Variation *between* strata — usually most of the variance — is eliminated by construction. **When it wins:** smooth payoffs where different regions of $[0,1)$ behave very differently. It is the simplest form of quasi-Monte Carlo.

### Rare Events: Importance Sampling by Exponential Tilting

For $P(X > t)$ with $t$ far in the tail, naive indicators are almost always 0. Instead sample from a *proposal* distribution concentrated where the event happens — here $N(\mu+\text{shift}, \sigma)$ with the default shift $\max(0, t-\mu)$ placing the proposal mean at the threshold when $t > \mu$ without shifting downward when $t < \mu$ — and reweight each sample by the likelihood ratio $w = \phi(x;\mu,\sigma)/\phi(x;\mu+\text{shift},\sigma)$, computed in log space as $\exp(\log\phi_{\text{orig}} - \log\phi_{\text{prop}})$. Tail hits then carry small weights instead of being one-in-a-thousand events. A proposal shifted too far produces a few enormous weights and the SE explodes — the relative SE (`se/value`) is your diagnostic.

### Bootstrap CIs, VaR, and Expected Shortfall

- **Bootstrap:** resample the observed data with replacement (`rng.choices`), recompute the statistic, and read off the $\alpha/2$ / $1-\alpha/2$ percentiles of the resampled statistics — a CI with no distributional assumptions.
- **Percentile (this lesson):** linear interpolation at rank $q(n-1)$ in the sorted data (the numpy `linear` default).
- **VaR (nearest-rank, this lesson's spec):** the empirical $\text{confidence}$-quantile defined as `sorted[ceil(confidence*n)-1]` (clamped). Deliberately *not* interpolated — on losses 1..100, VaR95 = 95 exactly.
- **Expected Shortfall (CVaR, simplified discrete `>= VaR` definition):** mean of all observed losses $\ge \text{VaR}$ — 97.5 on the same data. ES sees *how bad* the tail is; VaR only says where it starts. **Tie caveat:** because this simplified definition averages every observation at or above `VaR`, heavy ties right at `VaR` include all tied observations rather than splitting the boundary atom at exact probability $1 - \text{confidence}$ (unlike Rockafellar–Uryasev CVaR).

**Edge cases:** $n < 1$ (or pairs/strata/boot counts $< 1$), empty data, $q \notin [0,1]$, confidence/alpha outside $(0,1)$, and $\sigma \le 0$ all raise `ValueError`. Single-sample estimates report `standard_error = 0.0`. A zero-variance control falls back to $\beta = 0$.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 14-04
```

Open `work/14-04/montecarlo.py` and implement (all estimators take a `seed` and use their own `random.Random(seed)`; `Estimate` is a frozen dataclass with `value`, `standard_error`, `n`):

1. `_mean_se(values) -> (mean, se)` — sample sd (ddof=1) $/\sqrt{n}$; `se = 0.0` when $n < 2`.
2. `naive_estimate(sampler, payoff, n, seed=0)` — average `payoff(sampler(rng))` over `n` draws; validate $n \ge 1$. Types: `Sampler = Callable[[random.Random], float]`, `UniformSampler = Callable[[float], float]`.
3. `antithetic_estimate(uniform_sampler, payoff, n_pairs, seed=0)` — per pair `u = rng.random()`, average `payoff(f(u))` and `payoff(f(1-u))`; `Estimate.n` counts **pairs**.
4. `control_variate_estimate(sampler, payoff, control, control_mean, n, seed=0)` — $\beta = \text{cov}(y,c)/\text{var}(c)$ (sample, ddof=1); adjusted $y - \beta(c - \text{control\_mean})$; $\beta = 0$ fallback if $\text{var}(c) = 0$.
5. `stratified_estimate(uniform_sampler, payoff, n_strata, samples_per_stratum, seed=0)` — $u = (s + \text{rng.random()})/n\_strata$; estimate = mean of stratum means; SE $= \sqrt{\sum \text{var}_s/n_s}\ /\ n\_strata$ (strata with $<2$ samples contribute 0); $n = n\_strata \times$ samples-per-stratum.
6. `percentile(data, q)` — linear interpolation; validate non-empty, $0 \le q \le 1$.
7. `bootstrap_ci(data, statistic=None, n_boot=1000, seed=0, alpha=0.05)` — default statistic is the mean; resample via `rng.choices(data, k=len(data))`; return the $\alpha/2$, $1-\alpha/2$ percentiles.
8. `value_at_risk(losses, confidence=0.95)` — nearest-rank `sorted[ceil(confidence*n)-1]`, clamped; validate non-empty, $0 < \text{confidence} < 1$.
9. `expected_shortfall(losses, confidence=0.95)` — mean of losses $\ge$ VaR.
10. `normal_sf(x)` — $0.5\,\text{erfc}(x/\sqrt{2})$.
11. `naive_tail_estimate(threshold, mu, sigma, n, seed=0)` — $P(X>t)$, $X\sim N(\mu,\sigma)$, via indicator payoffs through `naive_estimate`.
12. `importance_sampling_tail(threshold, mu, sigma, n, seed=0, shift=None)` — proposal $N(\mu+\text{shift}, \sigma)$ (default shift $= \max(0, t-\mu)$); log-space likelihood-ratio weights; validate $\sigma > 0$, $n \ge 1$.

Run the automated test suite:
```bash
./learn test 14-04
```

---

## 4. Further Reading
- Paul Glasserman, *Monte Carlo Methods in Financial Engineering* (Springer, 2003) — antithetic/control variates, importance sampling, and tail estimation in depth.
- John C. Hull, *Options, Futures, and Other Derivatives* — VaR and Expected Shortfall definitions used by risk desks.
- Bradley Efron & Robert Tibshirani, *An Introduction to the Bootstrap* (1994) — percentile bootstrap confidence intervals.
