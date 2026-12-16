# Lesson 14-05: Numerical Linear Algebra & Optimization (LU/Cholesky, SVD & Gradient Methods)

**Track:** `14-numerical-quant` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min

> Prerequisite: 14-01 (floating-point stability) — every algorithm below is a fight against rounding error growth.

---

## 1. Why This Matters

- Solving $Ax=b$ is the inner loop of physics simulators, Kalman filters, portfolio optimization, and ML training (Newton steps, least-squares regression).
- Naive elimination without pivoting divides by a zero/tiny pivot and explodes; **partial pivoting** (always eliminate with the largest-magnitude entry in the column) keeps growth factors bounded.
- For symmetric positive definite (SPD) systems — covariances, Hessians of convex quadratics — **Cholesky** is twice as fast as LU and needs no pivoting: $A = LL^T$.
- Least squares $\min_x \|Ax-b\|$ for tall $A$ is solved stably by **QR** ($A=QR$, then $Rx=Q^Tb$), never by forming the normal equations $A^TA$ (which squares the condition number).
- Singular values / condition numbers tell you whether your model's answer is trustworthy or noise amplified by $10^{12}$.
- First-order optimizers (gradient descent, momentum, CG, L-BFGS) trade cheap iterations for slow convergence on ill-conditioned bowls — but they scale to millions of variables where direct factorizations cannot.

---

## 2. Core Mental Model

```text
 LU with partial pivoting (PA = LU)      QR via modified Gram-Schmidt (A = QR)
 ┌───────────────────────────┐           ┌──────────┐   ┌──────────────────┐
 │ U  U  U   <- upper        │  solve:   │  Q       │   │ R      (upper)   │
 │ L  U  U      L unit lower │  Ly=Pb    │ (tall,   │ = │                  │
 │ L  L  U      combined in  │  Ux=y     │  ortho.  │   │                  │
 │ L  L  L      one matrix   │           │  cols)   │   │  task: remove    │
 └───────────────────────────┘           └──────────┘   │  proj. on q_i    │
 piv[i] = original row now at i                        │  from each col   │
 Pb = [b[piv[i]]]  ->  forward sub. -> back sub.       └──────────────────┘
```

- **LU:** Combined storage — multipliers below the diagonal, $U$ on/above. At step $k$ swap in the row with max $|a_{ik}|$, $i\ge k$; pivot $<10^{-12}$ ⇒ `SingularMatrixError`.
- **Cholesky:** $L_{jj}=\sqrt{a_{jj}-\sum_{t<j}L_{jt}^2}$ (pivot $\le0$ ⇒ `NotSPDError`), $L_{ij}=(a_{ij}-\sum_{t<j}L_{it}L_{jt})/L_{jj}$. Only lower triangle filled; asymmetry $>10^{-9}$ ⇒ `ValueError`.
- **QR (modified Gram–Schmidt):** orthogonalize *as you go* — for each column subtract its projection on each existing $q_i$ immediately and renormalize. $m<n$ ⇒ `ValueError`; a zero residual column ⇒ `SingularMatrixError`. Least squares: $x=R^{-1}Q^Tb$ by back-substitution.
- **Jacobi eigensolver:** cyclic rotations $J_{pq}$ zero one off-diagonal pair at a time, preserving symmetry; accumulate eigenvectors in $V$. Stop when the off-diagonal Frobenius norm $<10^{-12}$ (≤100 sweeps). Return eigenvalues **descending**, eigenvectors as **columns** of $V$: $A\approx V\,\mathrm{diag}(\lambda)\,V^T$.
- **SVD via Gram matrix ($AA^T$ or $A^TA$):** form the smaller Gram matrix ($AA^T$ if $m\le n$, else $A^TA$) so `singular_values` returns $\min(m,n)$ singular values $\sigma_i=\sqrt{\lambda_i}$. For `svd_low_rank`, $u_i$ = eigenvectors of $AA^T$, $v_i=A^Tu_i/\sigma_i$, rank-$k$: $\sum_{i<k}\sigma_i u_iv_i^T$. ⚠️ Forming a Gram matrix **squares the condition number** — fine for this lesson's small well-conditioned tests, dangerous in production (use Golub–Kahan bidiagonalization). Clamp $k$ to $\min(m,n)$; $k<1$ ⇒ `ValueError`.
- **Power iteration:** $x\leftarrow Ax/\|Ax\|$ from normalized `[1, 2, ..., n]` (avoids orthogonal traps on constant-row-sum matrices); Rayleigh quotient $\lambda=x^TAx$; stop when $\|Ax-\lambda x\|<\mathrm{tol}$. Sign-normalize so the largest-|component| is positive.
- **Condition number:** $\kappa=\sigma_{\max}/\sigma_{\min}$ (`inf` if $\sigma_{\min}\le 10^{-12}\sigma_{\max}$). Roughly: you lose $\approx\log_{10}\kappa$ accurate digits.

### Optimizers (all take `f(x) -> (value, gradient)`, return `OptResult`, validate `max_iter >= 1`)

| Method | Per-iter cost | Step rule | Notes |
|---|---|---|---|
| Gradient descent | $O(1)$ grad | fixed `lr` | Converges linearly; tortoise on ill-conditioned bowls |
| Momentum (heavy-ball) | $O(1)$ grad | $v=\mu v+g,\ x-=lr\,v$ | Accelerates along valleys, oscillates across them |
| Conjugate gradient | $O(1)$ grad | Armijo backtracking, Polak–Ribière+ $\beta$ | Finite termination (~$n$ steps) on quadratics with exact line search; restart to $-g$ if not descent |
| L-BFGS | $O(mn)$ two-loop | Armijo backtracking | Limited-memory quasi-Newton; best default for smooth problems |

Shared Armijo backtracking (`_backtracking`): accept the first $\alpha\in\{1,\tfrac12,\tfrac14,\dots\}$ (≤40 halvings) with $f(x+\alpha d)\le f(x)+10^{-4}\alpha\, g^Td$.

**Edge cases (all raise `ValueError` unless noted):** ragged/empty matrices, dimension mismatches, non-square where square is required, asymmetric input to Cholesky/Jacobi, $m<n$ for QR, $k<1$ for low-rank SVD, `max_iter<1` for optimizers. Singular pivot ⇒ `SingularMatrixError`; non-SPD pivot ⇒ `NotSPDError` (both subclass `ValueError`).

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 14-05
```

Open `work/14-05/linalg.py` and implement (matrices are `list[list[float]]`, vectors `list[float]`, stdlib only):

1. Helpers: `transpose`, `matmul`, `matvec`, `identity(n)`, `norm`, `frob_norm`, `residual_max`, plus `_validate_matrix` (already provided — use it in every public function).
2. `lu_decompose(A) -> (LU, piv)`, `lu_solve(LU, piv, b)`, `solve_linear(A, b)`.
3. `cholesky(A)`, `solve_spd(A, b)`.
4. `qr_decompose(A)`, `solve_least_squares(A, b)`.
5. `jacobi_eigen_symmetric(A) -> (values_desc, V)`, `singular_values(A)`, `svd_low_rank(A, k)`, `power_iteration(A, n_iter=200, tol=1e-10)`, `condition_number(A)`.
6. Optimizers with `OptResult(x, f_value, grad_norm, iterations, converged)`: `gradient_descent`, `momentum`, `conjugate_gradient`, `lbfgs`, sharing `_backtracking`.

Run the automated test suite:
```bash
./learn test 14-05
./learn test 14-05 --solution
```

---

## 4. Further Reading
- Gene H. Golub & Charles F. Van Loan, *Matrix Computations* — the standard text for LU/QR/SVD stability analysis.
- Jorge Nocedal & Stephen J. Wright, *Numerical Optimization* — CG, quasi-Newton, and L-BFGS theory and line searches.
- Lloyd N. Trefethen & David Bau III, *Numerical Linear Algebra* — lucid first-principles treatment of pivoting, QR, and eigenproblems.
