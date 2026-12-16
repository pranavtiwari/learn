# Lesson 14-05: Numerical Linear Algebra & Optimization (LU/Cholesky, SVD & Gradient Methods)

**Track:** `14-numerical-quant` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min

> Prerequisite: 14-01 (floating-point stability) — every algorithm below is a fight against rounding error growth.

---

## 1. Why This Matters

Solving $Ax = b$, fitting least-squares regressions, extracting principal singular components, and minimizing smooth objectives form the computational inner loop of physics simulators, Kalman filters, quantitative portfolio optimizers, and machine learning training. Yet naive textbook recipes break badly in finite-precision `float64`: Gaussian elimination without pivoting divides by zero on `[[0, 1], [1, 0]]` and amplifies rounding error exponentially on small pivots; forming normal equations $A^T A x = A^T b$ squares the condition number and erases half your accurate digits; and unscaled gradient descent zig-zags endlessly across narrow valleys.

Numerical linear algebra trades brute-force algebra for **pivot discipline**, **orthogonality**, and **structural exploitation**. **LU with partial pivoting** bounds element growth for general square systems; **Cholesky** ($A = LL^T$) cuts work in half with zero pivoting when $A$ is symmetric positive definite (SPD); **Modified Gram–Schmidt QR** solves overdetermined least squares orthogonally; and **singular values / condition numbers** quantify whether your solution is trustworthy or amplified noise.

When dimensions outgrow $O(n^3)$ direct factorizations, iterative **first-order and quasi-Newton optimizers** (Gradient Descent, Heavy-Ball Momentum, Conjugate Gradient, L-BFGS) navigate curvature using only function/gradient evaluations and Armijo line search. Implementing the full stack in pure Python turns library calls (`numpy.linalg`, `scipy.optimize`) into transparent machinery.

---

## 2. Core Mental Model

### 2.1 Direct Solvers: LU with Partial Pivoting & Cholesky

```text
 LU with partial pivoting (PA = LU)      QR via modified Gram-Schmidt (A = QR)
 ┌───────────────────────────┐           ┌──────────┐   ┌──────────────────┐
 │ U  U  U   <- upper        │  solve:   │  Q       │   │ R      (upper)   │
 │ L  U  U      L unit lower │  Ly=Pb    │ (tall,   │ = │                  │
 │ L  L  U      combined in  │  Ux=y     │  ortho.  │   │                  │
 │ L  L  L      one matrix   │           │  cols)   │   │  subtract proj.  │
 └───────────────────────────┘           └──────────┘   │  on q_i in-place │
 piv[i] = original row now at i                         └──────────────────┘
 Pb = [b[piv[i]]]  ->  forward sub. -> back sub.
```

- **LU (`lu_decompose` / `lu_solve`):** Packs unit-lower $L$ below the diagonal and $U$ on/above it in one matrix. At column $k$, swap in row $p \ge k$ maximizing $|LU_{pk}|$ (updating both matrix rows and `piv`). If the best pivot is `< 1e-12`, raise `SingularMatrixError`. Swapping keeps multipliers $|L_{ik}| \le 1$, preventing catastrophic rounding growth. Solve $PA = LU$ via `Pb = [b[piv[i]]]`, forward substitution ($Ly = Pb$, unit diagonal), and back substitution ($Ux = y$).
- **Cholesky (`cholesky` / `solve_spd`):** When $A$ is symmetric ($|a_{ij} - a_{ji}| \le 10^{-9}$) and positive definite, $A = L L^T$ costs $\sim \frac{1}{3}n^3$ flops (half of LU) and needs no pivoting:
  $$L_{jj} = \sqrt{A_{jj} - \sum_{t<j} L_{jt}^2}, \qquad L_{ij} = \frac{A_{ij} - \sum_{t<j} L_{it} L_{jt}}{L_{jj}} \quad (i > j)$$
  A non-positive diagonal pivot ($\le 0$) raises `NotSPDError`; entries above the diagonal remain `0.0`.

### 2.2 QR Decomposition (Modified Gram–Schmidt) & Least Squares

For tall matrices ($m \ge n$), **Modified Gram–Schmidt** orthogonalizes column $j$ against each earlier unit vector $q_i$ *immediately in-place* (`R[i][j] = dot(q_i, v_j); v_j -= R[i][j] * q_i`) rather than against the un-updated original column (Classical Gram–Schmidt loses orthogonality rapidly when columns are nearly collinear). A zero residual norm signals linearly dependent columns (`SingularMatrixError`).

Once $A = QR$, least squares $\min_x \|Ax - b\|_2$ reduces cleanly to $Rx = Q^T b$ solved by back-substitution. Never form $A^T A x = A^T b$: squaring $A$ squares the condition number $\kappa(A^T A) = \kappa(A)^2$, wiping out twice as many floating-point digits on ill-conditioned regressions.

### 2.3 Symmetric Eigenvalues (Jacobi), SVD & Conditioning

- **Cyclic Jacobi eigensolver (`jacobi_eigen_symmetric`):** Eliminates off-diagonal pairs $(p, q)$ iteratively via orthogonal Givens rotations $(c, s)$ with $\tau = (a_{qq} - a_{pp})/(2a_{pq})$ and $t = \operatorname{sign}(\tau)/(|\tau| + \sqrt{1+\tau^2})$, preserving symmetry while driving the off-diagonal Frobenius norm below `1e-12` (≤ 100 sweeps). Accumulates eigenvectors as columns of $V$ and sorts eigenvalues descending so $A \approx V \operatorname{diag}(\lambda) V^T$.
- **SVD via Gram matrix & Condition Number:** Form the smaller Gram matrix ($AA^T$ if $m \le n$, else $A^T A$) and run Jacobi to obtain $\sigma_i = \sqrt{\max(0, \lambda_i)}$ (`singular_values`). For `svd_low_rank(A, k)`, extract $u_i$ from $AA^T$, compute $v_i = A^T u_i / \sigma_i$ (skipping $\sigma_i \le 10^{-12}$), and sum $\sum_{i<k} \sigma_i u_i v_i^T$. *Trade-off:* Gram matrices square $\kappa(A)$—acceptable for small, well-conditioned exercises here, whereas production LAPACK uses Golub–Kahan bidiagonalization. **Condition number** $\kappa(A) = \sigma_{\max} / \sigma_{\min}$ (`inf` if $\sigma_{\min} \le 10^{-12}\sigma_{\max}$) estimates precision loss: expect to lose $\approx \log_{10} \kappa$ decimal digits.
- **Power iteration (`power_iteration`):** Starts deterministically from normalized `[1, 2, ..., n]` (avoiding orthogonal cancellation on symmetric constant-row-sum matrices like `ones`), iterates $y = Ax$, Rayleigh quotient $\lambda = x^T y$, and stops when $\|y - \lambda x\|_2 < \text{tol}$. Flip the output sign if the largest-magnitude component is negative.

### 2.4 First-Order & Quasi-Newton Optimization

All four optimizers accept `f(x) -> (value, gradient)` and return `OptResult(x, f_value, grad_norm, iterations, converged)`:

| Method | Per-Iter Cost | Step / Update Rule | Behavior on Curved Valleys |
|---|---|---|---|
| **Gradient Descent** | $O(n)$ | Fixed `lr`: $x \leftarrow x - \alpha g$ | Converges linearly; slow on ill-conditioned bowls |
| **Momentum** | $O(n)$ | Heavy-ball: $v = \mu v + g,\ x \leftarrow x - \text{lr}\,v$ | Accelerates along valleys; can overshoot |
| **Conjugate Gradient** | $O(n)$ | Polak–Ribière+ $\beta$, Armijo search | Rapid on quadratics/smooth functions; restarts to $-g$ if $g^T d \ge 0$ |
| **L-BFGS** | $O(mn)$ | Two-loop Hessian inverse approx + Armijo | Quasi-Newton superlinear convergence; best general smooth default |

`_backtracking(f, x, g, d, f0)` tests $\alpha \in \{1, \tfrac{1}{2}, \tfrac{1}{4}, \dots\}$ (up to 40 halvings) until the **Armijo sufficient decrease** condition holds: $f(x + \alpha d) \le f(x) + 10^{-4}\alpha (g^T d)$. In `lbfgs`, store $(s_k, y_k)$ curvature pairs only when $s_k^T y_k > 10^{-12}$ so the implicit Hessian stays positive definite.

### 2.5 Failure Modes & Edge Cases

- **Shape & domain validation:** Every public matrix function must validate via `_validate_matrix` (raising `ValueError` on empty, ragged, mismatched, or non-square inputs). Check symmetry (`|a_ij - a_ji| > 1e-9`) *before* Cholesky or Jacobi loops.
- **Hierarchy of exceptions:** `SingularMatrixError` and `NotSPDError` both subclass `ValueError`—raising them specifically on zero/tiny pivots, dependent QR columns, or non-SPD matrices preserves clean error handling.
- **Pre-clamp validation in `svd_low_rank`:** Raise `ValueError` for `k < 1` *before* clamping `k` to `min(m, n)`.
- **Optimizer stopping & step counting:** Validate `max_iter >= 1`. Check `grad_norm < tol` *before* taking step 1 so an already-optimal `x0` reports `iterations=0, converged=True`; otherwise count actual iterations taken.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 14-05
```

Open `work/14-05/linalg.py` (using `Matrix = list[list[float]]`, `Vector = list[float]`, stdlib only) and implement:

1. **Helpers & Errors:** `SingularMatrixError`, `NotSPDError`, `transpose`, `matmul`, `matvec`, `identity(n)`, `norm(x)`, `frob_norm(A)`, `residual_max(A, x, b)` (using the provided `_validate_matrix`).
2. **LU & Cholesky:** `lu_decompose(A)`, `lu_solve(LU, piv, b)`, `solve_linear(A, b)`, `cholesky(A)`, `solve_spd(A, b)`.
3. **QR & Least Squares:** `qr_decompose(A)` (modified Gram–Schmidt, $m \ge n$), `solve_least_squares(A, b)`.
4. **Eigenvalues, SVD & Conditioning:** `jacobi_eigen_symmetric(A)`, `singular_values(A)`, `svd_low_rank(A, k)`, `power_iteration(A, n_iter=200, tol=1e-10)`, `condition_number(A)`.
5. **Optimizers:** `OptResult`, `_backtracking(f, x, g, d, f0)`, `gradient_descent`, `momentum`, `conjugate_gradient`, `lbfgs`.

Run the automated test suite:
```bash
./learn test 14-05
./learn test 14-05 --solution
```

---

## 4. Further Reading

- [Paper Distillation: What Every Computer Scientist Should Know About Floating-Point Arithmetic](../../../papers/floating-point-arithmetic.md) — rounding error foundations behind pivoting and conditioning.
- Gene H. Golub & Charles F. Van Loan, *Matrix Computations* — the standard reference on LU pivoting, Cholesky, QR, and SVD stability.
- Jorge Nocedal & Stephen J. Wright, *Numerical Optimization* — Armijo line search, nonlinear CG, and L-BFGS two-loop recursion.
- Lloyd N. Trefethen & David Bau III, *Numerical Linear Algebra* — first-principles geometric treatment of conditioning, QR, and Jacobi methods.
