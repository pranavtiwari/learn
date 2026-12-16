# Hints for 14-05: Numerical Linear Algebra & Optimization

## Level 1 — Factorization Shapes & Storage

Think in terms of *what is packed where*:

- `lu_decompose`: one matrix holds unit-lower $L$ **below** the diagonal and $U$ **on/above** it. `piv[i]` records which original row sits at position `i` after all swaps, so applying the permutation to a vector is just `Pb = [b[piv[i]]]`.
- `cholesky`: only the lower triangle is filled; everything above the diagonal stays `0.0` in the returned matrix.
- `qr_decompose`: keep working **columns** as vectors, orthogonalize them one at a time (modified Gram–Schmidt), then rebuild the row-major `Q`. `R` is $n\times n$ upper-triangular.
- `jacobi_eigen_symmetric`: eigenvectors live in the **columns** of `V`, re-sorted so eigenvalues come out descending.
- Shape-check everything first with `_validate_matrix(A, square=True)` where a square is required — most errors are dimension bugs, not algorithm bugs.

## Level 2 — Elimination, Rotation & Triangular Solves

### LU / triangular solves
For each column `k`: pick the row `p >= k` maximizing `|LU[p][k]|`; if that max is `< 1e-12` raise `SingularMatrixError`. Swap rows (in the matrix *and* in `piv`), then for each row below compute the multiplier `LU[i][k] /= LU[k][k]` and subtract `multiplier * row k` from row `i` (columns `> k`).

`lu_solve`: permute `b`, forward-substitute through unit `L` (no division), then back-substitute through `U` (divide by the diagonal).

### Cholesky
For column `j`: `pivot = A[j][j] - sum(L[j][t]**2 for t < j)`; `pivot <= 0` means `NotSPDError`; `L[j][j] = sqrt(pivot)`; entries below divide the deflated `A[i][j]` by `L[j][j]`. Check symmetry (|a_ij − a_ji| > 1e-9 ⇒ `ValueError`) *before* the loop.

### Jacobi rotation
For a pair `(p, q)` with `a_pq != 0`: `tau = (a_qq - a_pp) / (2 a_pq)`, `t = sign(tau) / (|tau| + sqrt(1 + tau^2))`, `c = 1/sqrt(1+t^2)`, `s = t*c`. Then `a_pp -= t*a_pq`, `a_qq += t*a_pq`, `a_pq = a_qp = 0`, rotate rows/columns `p,q` of `A` and columns `p,q` of `V` by `(c, s)`.

### QR least squares
After `Q, R = qr_decompose(A)`, the least-squares solution is `x = R^-1 (Q^T b)`: form `Q^T b` by dot products with columns of `Q`, then reuse a plain upper-triangular back-substitution. Never form `A^T A` — that squares the condition number.

## Level 3 — SVD from $AA^T$, Power Iteration & Optimizer Pitfalls

### SVD-derived quantities
`singular_values`: eigendecompose the smaller Gram matrix (`A @ A^T` if `m <= n` else `A^T @ A`) with your Jacobi solver, take `sqrt(max(0, λ))` (eigenvalues can be tiny negatives from rounding). `svd_low_rank`: the eigenvectors $u_i$ are columns of the Jacobi `V` of `A @ A^T`; set $v_i = A^T u_i / \sigma_i$ (skip $\sigma_i \le 10^{-12}$) and accumulate $\sigma_i \cdot \mathrm{outer}(u_i, v_i)$; clamp `k` to `min(m, n)`, but reject `k < 1` *before* clamping.

### Power iteration
Start `x` as normalized `[1, 2, ..., n]` (deterministic — no RNG, and avoids orthogonal traps on constant-row-sum matrices). Each step: `y = A x`, `λ = x·y` (Rayleigh quotient, valid since `x` is unit), residual `||y − λx||`; if `< tol` stop, else `x = y/||y||`. Finally flip the sign of `x` if its largest-|component| entry is negative.

### Optimizers
Share one Armijo helper: try `α = 1, 0.5, 0.25, …` (≤40 halvings), accept when `f(x+αd) <= f(x) + 1e-4 * α * (g·d)`. Pitfalls:

- **CG:** if `g·d >= 0` the direction is not a descent direction — restart with `d = -g`. Polak–Ribière+: `β = max(0, g_new·(g_new − g) / (g·g))`, `d = -g_new + β d`.
- **L-BFGS two-loop:** loop newest→oldest accumulating `α`s into `q`, scale by `γ = (s·y)/(y·y)` of the *last* pair, then loop oldest→newest. Only store a pair when `s·y > 1e-12`.
- Count `iterations` as steps actually taken, and check `grad_norm < tol` *before* stepping so an already-optimal `x0` reports 0 iterations.
- Sanity check on `f(x) = Σ(x_i − c_i)^2` with `lr=0.1`: GD needs ~92 iterations to reach `grad_norm < 1e-8` here, while CG/L-BFGS finish in a handful — if yours don't, the line search or $\beta$ recurrence is wrong.
