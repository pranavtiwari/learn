# Hints for 14-04: Monte Carlo Variance Reduction & Tail Risk

## Level 1 — The Error Is 1/sqrt(N), So Cut Variance, Not Just Add Samples

Every estimator here returns `Estimate(value, standard_error, n)` where the standard error is the sample standard deviation (ddof=1) divided by `sqrt(n)` of the *per-unit values being averaged* — for antithetic that unit is a pair average, for stratified it is the mean of stratum means. Quadrupling `n` only halves the error, so variance reduction is the real lever: pair each draw with a negatively correlated twin (antithetic), subtract a correlated term whose mean you know exactly (control variate), or force draws to cover [0,1) evenly (stratified). Rare events need a fourth idea: sample from a tilted distribution where the event is common and reweight (importance sampling).

### Seeding discipline

Build one `random.Random(seed)` per estimator call and draw everything from it in a fixed order. Tests compare seeded runs exactly, so never touch the global `random` module and never sort or shuffle draws midway.

## Level 2 — Pairing, Regression Adjustment, and Stratified Standard Errors

- **Antithetic:** per pair draw one `u = rng.random()`, evaluate the payoff at `f(u)` and `f(1-u)`, average the two. The pair average is the unit for `value`/`standard_error`, and `Estimate.n` counts pairs.
- **Control variate:** collect `(y_i, c_i)` from the same draw `x_i`. Set `beta = cov(y,c)/var(c)` with sample (ddof=1) moments — the ddof cancels in the ratio. Adjusted samples are `y - beta*(c - control_mean)`; if `var(c) == 0` fall back to `beta = 0` (the naive values).
- **Stratified:** stratum `s` draws `u = (s + rng.random())/n_strata`. The estimate is the plain mean of stratum means, but the SE pools within-stratum variance: `sqrt(sum(var_s/n_s))/n_strata`, with a stratum of <2 samples contributing 0.
- **Percentile:** linear interpolation at rank `q*(n-1)` over the sorted data (the numpy default). **Bootstrap CI:** resample with `rng.choices(data, k=len(data))`, recompute the statistic, and take the `alpha/2` and `1-alpha/2` percentiles.

## Level 3 — Likelihood Ratios in Log Space and the Nearest-Rank VaR Spec

- **Importance sampling:** shift the Gaussian proposal mean to the threshold when above the mean (`shift = max(0.0, threshold - mu)` by default). For each tail hit compute `w = exp(logpdf_orig(x) - logpdf_prop(x))` with `logpdf(m) = -0.5*((x-m)/sigma)^2 - log(sigma) - 0.5*log(2*pi)`; non-hits contribute 0. Never exponentiate the raw density ratio — the log form is what keeps far-tail weights finite.
- **VaR (nearest-rank, this lesson's spec):** sort losses and take index `ceil(confidence*n)-1`, clamped into range. Expected Shortfall is the plain mean of losses `>= VaR`; with 1..100 at 95% that is mean(95..100) = 97.5. Note this differs from the interpolated `percentile` — do not reuse it for VaR.
- **Pitfalls:** antithetic only helps when the payoff is monotone (for a symmetric payoff like `(u-0.5)**2` the pair is *positively* correlated and hurts); a control variate with the wrong known mean silently biases every adjusted sample; a proposal shifted too far makes a few enormous weights dominate (watch `standard_error` relative to `value`).
