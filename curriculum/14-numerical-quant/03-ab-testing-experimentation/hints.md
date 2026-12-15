# Hints for 14-03: Experimentation & A/B Testing Evaluator

## Level 1 — Power Formula & Which Test When
- Continuous sizing: `n = ceil(2*sigma^2*(z_{1-alpha/2}+z_power)^2/mde^2)` per group, with `z_power = NormalDist().inv_cdf(power)` (not `1-alpha`). Check against `sigma=10, mde=1` -> 1570.
- Proportions: `p2 = p1+mde`, `pbar=(p1+p2)/2`; the first SE term uses the pooled rate, the second is unpooled.
- Continuous metric with possibly unequal variances -> Welch; binary metric with counts -> pooled two-proportion z. Always run the SRM check before trusting either.

## Level 2 — t-Tails, Chi-Square Tails, and CUPED
- Welch: `t=(ma-mb)/sqrt(va/na+vb/nb)` (sample variances, ddof=1); Satterthwaite `df = (va/na+vb/nb)^2 / ((va/na)^2/(na-1)+(vb/nb)^2/(nb-1))`; then `p = I_{df/(df+t^2)}(df/2, 1/2)`.
- SRM: `chi2 = sum((o-e)^2/e)`, `e=N*p`, and `p = Q(df/2, chi2/2)` (upper tail). Sanity anchor: chi2=2 on df=2 gives `p = e^-1 ≈ 0.3679`.
- CUPED: `theta = Cov(y,x)/Var(x)` (ddof cancels in the ratio); adjusted `y - theta*(x-mean(x))` preserves the mean and cuts variance by the `rho^2` share. Covariate must be pre-experiment.

## Level 3 — Incomplete Beta/Gamma Continued Fractions & OBF
- `_betainc(a,b,x)`: prefactor `bt = exp(lgamma(a+b)-lgamma(a)-lgamma(b)+a*log(x)+b*log(1-x))`; if `x < (a+1)/(a+b+2)` return `bt*betacf(a,b,x)/a` else `1-bt*betacf(b,a,1-x)/b`. Guard denominators near zero with a tiny `fpmin` (1e-300) in the modified Lentz iteration.
- `_gammaincc(a,x)`: if `x < a+1` compute lower `P` by series (`gser`) and return `1-P`; else compute `Q` directly by continued fraction (`gcf`). Both use the `exp(-x + a*log(x) - lgamma(a))` prefactor.
- OBF: boundary at fraction `t` is `z_{1-alpha/2}/sqrt(t)` (3.92 at t=0.25); stopped iff any `|z_k|` exceeds the boundary at its own `t_k`. A z of 2.0 at t=0.25 must *not* stop — that's the peeking trap. For extreme z tails use `math.erfc(abs(z)/sqrt(2))` instead of `2*(1-Phi(|z|))` to avoid cancellation.
