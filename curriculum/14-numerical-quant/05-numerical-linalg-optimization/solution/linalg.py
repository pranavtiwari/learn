"""Lesson 14-05: Numerical linear algebra & optimization in pure Python.

Matrices are ``list[list[float]]`` (row-major), vectors are ``list[float]``.
Every public function validates shapes and raises ``ValueError`` on
ragged / mismatched / non-square-where-square-required inputs.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

Matrix = list[list[float]]
Vector = list[float]
Objective = Callable[[Vector], tuple[float, Vector]]


class SingularMatrixError(ValueError):
    """Raised when a factorization encounters a (near-)zero pivot."""


class NotSPDError(ValueError):
    """Raised when a matrix is not symmetric positive definite."""


# --------------------------------------------------------------------------
# Validation helpers
# --------------------------------------------------------------------------

def _validate_matrix(A: Matrix, *, square: bool = False, name: str = "A") -> tuple[int, int]:
    """Return (rows, cols); raise ValueError if empty/ragged/wrong shape."""
    if not isinstance(A, (list, tuple)) or len(A) == 0:
        raise ValueError(f"{name} must be a non-empty matrix")
    cols = len(A[0])
    if cols == 0:
        raise ValueError(f"{name} must have at least one column")
    for row in A:
        if len(row) != cols:
            raise ValueError(f"{name} must be rectangular (ragged row found)")
    if square and len(A) != cols:
        raise ValueError(f"{name} must be square, got {len(A)}x{cols}")
    return len(A), cols


def _validate_vector(x: Vector, *, length: int | None = None, name: str = "x") -> int:
    if not isinstance(x, (list, tuple)) or len(x) == 0:
        raise ValueError(f"{name} must be a non-empty vector")
    if length is not None and len(x) != length:
        raise ValueError(f"{name} must have length {length}, got {len(x)}")
    return len(x)


def _validate_symmetric(A: Matrix, tol: float = 1e-9) -> None:
    n = len(A)
    for i in range(n):
        for j in range(i + 1, n):
            if abs(A[i][j] - A[j][i]) > tol:
                raise ValueError("matrix must be symmetric")


def _dot(x: Sequence[float], y: Sequence[float]) -> float:
    return sum(a * b for a, b in zip(x, y))


# --------------------------------------------------------------------------
# Basic operations
# --------------------------------------------------------------------------

def transpose(A: Matrix) -> Matrix:
    m, n = _validate_matrix(A)
    return [[A[i][j] for i in range(m)] for j in range(n)]


def matmul(A: Matrix, B: Matrix) -> Matrix:
    m, k = _validate_matrix(A, name="A")
    k2, n = _validate_matrix(B, name="B")
    if k != k2:
        raise ValueError(f"matmul dimension mismatch: {m}x{k} @ {k2}x{n}")
    return [[sum(A[i][t] * B[t][j] for t in range(k)) for j in range(n)] for i in range(m)]


def matvec(A: Matrix, x: Vector) -> Vector:
    m, n = _validate_matrix(A)
    _validate_vector(x, length=n)
    return [sum(A[i][j] * x[j] for j in range(n)) for i in range(m)]


def identity(n: int) -> Matrix:
    if n < 1:
        raise ValueError("identity size must be >= 1")
    return [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]


def norm(x: Vector) -> float:
    _validate_vector(x)
    return math.sqrt(sum(v * v for v in x))


def frob_norm(A: Matrix) -> float:
    _validate_matrix(A)
    return math.sqrt(sum(v * v for row in A for v in row))


def residual_max(A: Matrix, x: Vector, b: Vector) -> float:
    """Return max_i |(A x - b)_i|."""
    m, n = _validate_matrix(A)
    _validate_vector(x, length=n)
    _validate_vector(b, length=m, name="b")
    ax = matvec(A, x)
    return max(abs(ax[i] - b[i]) for i in range(m))


# --------------------------------------------------------------------------
# LU with partial pivoting
# --------------------------------------------------------------------------

def lu_decompose(A: Matrix) -> tuple[Matrix, list[int]]:
    """Combined LU (unit L below diag, U on/above) with partial pivoting.

    ``piv[i]`` is the original row index now at position ``i``, so with
    ``Pb = [b[piv[i]]]`` we have ``PA = LU``.
    """
    n, _ = _validate_matrix(A, square=True)
    LU: Matrix = [[float(A[i][j]) for j in range(n)] for i in range(n)]
    piv = list(range(n))
    for k in range(n):
        p = max(range(k, n), key=lambda i: abs(LU[i][k]))
        if abs(LU[p][k]) < 1e-12:
            raise SingularMatrixError(f"singular matrix: pivot {k} is ~0")
        if p != k:
            LU[k], LU[p] = LU[p], LU[k]
            piv[k], piv[p] = piv[p], piv[k]
        for i in range(k + 1, n):
            LU[i][k] /= LU[k][k]
            factor = LU[i][k]
            for j in range(k + 1, n):
                LU[i][j] -= factor * LU[k][j]
    return LU, piv


def _solve_upper(U: Matrix, b: Vector) -> Vector:
    n = len(b)
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        if abs(U[i][i]) < 1e-12:
            raise SingularMatrixError(f"singular triangular system at row {i}")
        s = b[i] - sum(U[i][j] * x[j] for j in range(i + 1, n))
        x[i] = s / U[i][i]
    return x


def lu_solve(LU: Matrix, piv: Sequence[int], b: Vector) -> Vector:
    n, _ = _validate_matrix(LU, square=True, name="LU")
    _validate_vector(b, length=n, name="b")
    if len(piv) != n or sorted(piv) != list(range(n)):
        raise ValueError("piv must be a permutation of range(n)")
    pb = [float(b[piv[i]]) for i in range(n)]
    # Forward substitution with unit lower L.
    y = [0.0] * n
    for i in range(n):
        y[i] = pb[i] - sum(LU[i][j] * y[j] for j in range(i))
    return _solve_upper(LU, y)


def solve_linear(A: Matrix, b: Vector) -> Vector:
    n, _ = _validate_matrix(A, square=True)
    _validate_vector(b, length=n, name="b")
    LU, piv = lu_decompose(A)
    return lu_solve(LU, piv, b)


# --------------------------------------------------------------------------
# Cholesky (SPD only)
# --------------------------------------------------------------------------

def cholesky(A: Matrix) -> Matrix:
    """Lower-triangular L with A = L L^T; zeros above the diagonal."""
    n, _ = _validate_matrix(A, square=True)
    _validate_symmetric(A)
    L: Matrix = [[0.0] * n for _ in range(n)]
    for j in range(n):
        pivot = A[j][j] - sum(L[j][t] * L[j][t] for t in range(j))
        if pivot <= 0.0:
            raise NotSPDError(f"matrix is not SPD: pivot {j} is {pivot} <= 0")
        L[j][j] = math.sqrt(pivot)
        for i in range(j + 1, n):
            s = A[i][j] - sum(L[i][t] * L[j][t] for t in range(j))
            L[i][j] = s / L[j][j]
    return L


def solve_spd(A: Matrix, b: Vector) -> Vector:
    n, _ = _validate_matrix(A, square=True)
    _validate_vector(b, length=n, name="b")
    L = cholesky(A)
    y = [0.0] * n
    for i in range(n):
        y[i] = (b[i] - sum(L[i][j] * y[j] for j in range(i))) / L[i][i]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (y[i] - sum(L[j][i] * x[j] for j in range(i + 1, n))) / L[i][i]
    return x


# --------------------------------------------------------------------------
# QR via modified Gram-Schmidt + least squares
# --------------------------------------------------------------------------

def qr_decompose(A: Matrix) -> tuple[Matrix, Matrix]:
    """Q (m x n, orthonormal columns) and R (n x n upper) with A = Q R."""
    m, n = _validate_matrix(A)
    if m < n:
        raise ValueError(f"qr_decompose requires m >= n, got {m}x{n}")
    # Columns of A as working vectors (modified Gram-Schmidt).
    cols: list[Vector] = [[float(A[i][j]) for i in range(m)] for j in range(n)]
    qcols: list[Vector] = []
    R: Matrix = [[0.0] * n for _ in range(n)]
    for j in range(n):
        v = list(cols[j])
        for i in range(j):
            R[i][j] = _dot(qcols[i], v)
            for r in range(m):
                v[r] -= R[i][j] * qcols[i][r]
        nv = norm(v)
        if nv < 1e-12:
            raise SingularMatrixError(f"column {j} is (near-)dependent: zero column in QR")
        R[j][j] = nv
        qcols.append([t / nv for t in v])
    Q: Matrix = [[qcols[j][i] for j in range(n)] for i in range(m)]
    return Q, R


def solve_least_squares(A: Matrix, b: Vector) -> Vector:
    """Least-squares solution of min ||A x - b|| via QR back-substitution."""
    m, n = _validate_matrix(A)
    _validate_vector(b, length=m, name="b")
    Q, R = qr_decompose(A)
    qtb = [sum(Q[i][j] * b[i] for i in range(m)) for j in range(n)]
    return _solve_upper(R, qtb)


# --------------------------------------------------------------------------
# Jacobi eigendecomposition for symmetric matrices
# --------------------------------------------------------------------------

def jacobi_eigen_symmetric(A: Matrix) -> tuple[list[float], Matrix]:
    """Eigenvalues (descending) and V (eigenvectors as columns): A ~= V diag V^T."""
    n, _ = _validate_matrix(A, square=True)
    _validate_symmetric(A)
    a: Matrix = [
        [0.5 * (float(A[i][j]) + float(A[j][i])) for j in range(n)]
        for i in range(n)
    ]
    V: Matrix = identity(n)
    scale = frob_norm(a)
    if scale == 0.0:
        return [0.0] * n, V
    conv_tol = 1e-12 * scale
    skip_tol = 1e-15 * scale

    def off_frobenius() -> float:
        return math.sqrt(2.0 * sum(a[p][q] * a[p][q] for p in range(n) for q in range(p + 1, n)))

    for _sweep in range(100):
        if off_frobenius() < conv_tol:
            break
        for p in range(n):
            for q in range(p + 1, n):
                if abs(a[p][q]) < skip_tol:
                    continue
                app, aqq, apq = a[p][p], a[q][q], a[p][q]
                tau = (aqq - app) / (2.0 * apq)
                t = (1.0 if tau >= 0 else -1.0) / (abs(tau) + math.sqrt(1.0 + tau * tau))
                c = 1.0 / math.sqrt(1.0 + t * t)
                s = t * c
                a[p][p] = app - t * apq
                a[q][q] = aqq + t * apq
                a[p][q] = a[q][p] = 0.0
                for r in range(n):
                    if r != p and r != q:
                        arp, arq = a[r][p], a[r][q]
                        a[r][p] = a[p][r] = c * arp - s * arq
                        a[r][q] = a[q][r] = s * arp + c * arq
                for r in range(n):
                    vrp, vrq = V[r][p], V[r][q]
                    V[r][p] = c * vrp - s * vrq
                    V[r][q] = s * vrp + c * vrq
    values = [a[i][i] for i in range(n)]
    order = sorted(range(n), key=lambda i: values[i], reverse=True)
    sorted_values = [values[i] for i in order]
    Vsorted: Matrix = [[V[i][order[j]] for j in range(n)] for i in range(n)]
    return sorted_values, Vsorted


# --------------------------------------------------------------------------
# SVD-derived quantities (via A A^T eigendecomposition)
# --------------------------------------------------------------------------

def singular_values(A: Matrix) -> list[float]:
    """Singular values (descending) via the smaller Gram matrix (AA^T or A^T A)."""
    m, n = _validate_matrix(A)
    gram = matmul(A, transpose(A)) if m <= n else matmul(transpose(A), A)
    eigvals, _ = jacobi_eigen_symmetric(gram)
    return [math.sqrt(max(0.0, v)) for v in eigvals]


def svd_low_rank(A: Matrix, k: int) -> Matrix:
    """Best rank-k approximation sum_{i<k} sigma_i u_i v_i^T (via AA^T)."""
    m, n = _validate_matrix(A)
    if k < 1:
        raise ValueError("k must be >= 1")
    k = min(k, min(m, n))
    gram = matmul(A, transpose(A))
    eigvals, W = jacobi_eigen_symmetric(gram)  # columns of W are u_i
    result: Matrix = [[0.0] * n for _ in range(m)]
    At = transpose(A)
    for idx in range(min(k, m)):
        sigma = math.sqrt(max(0.0, eigvals[idx]))
        if sigma <= 1e-12:
            continue
        u = [W[i][idx] for i in range(m)]
        atu = matvec(At, u)
        v = [t / sigma for t in atu]
        for i in range(m):
            for j in range(n):
                result[i][j] += sigma * u[i] * v[j]
    return result


def condition_number(A: Matrix) -> float:
    """sigma_max / sigma_min; inf when sigma_min <= 1e-12 * sigma_max (singular)."""
    sv = singular_values(A)
    if sv[0] == 0.0 or sv[-1] <= 1e-12 * sv[0]:
        return float("inf")
    return sv[0] / sv[-1]


# --------------------------------------------------------------------------
# Power iteration
# --------------------------------------------------------------------------

def power_iteration(A: Matrix, n_iter: int = 200, tol: float = 1e-10) -> tuple[float, Vector]:
    """Dominant eigenpair by power iteration (deterministic [1, 2, ..., n] start)."""
    n, _ = _validate_matrix(A, square=True)
    if n_iter < 1:
        raise ValueError("n_iter must be >= 1")
    raw = [float(i + 1) for i in range(n)]
    raw_norm = norm(raw)
    x = [v / raw_norm for v in raw]
    lam = 0.0
    for _ in range(n_iter):
        ax = matvec(A, x)
        lam = _dot(x, ax)  # Rayleigh quotient (x is unit)
        resid = norm([ax[i] - lam * x[i] for i in range(n)])
        ny = norm(ax)
        if ny < 1e-15:
            raise SingularMatrixError("power iteration hit a zero vector (nullspace start)")
        x = [t / ny for t in ax]
        if resid < tol:
            break
    ax = matvec(A, x)
    lam = _dot(x, ax)
    # Sign-normalize: largest-|component| entry positive.
    lead = max(range(n), key=lambda i: abs(x[i]))
    if x[lead] < 0:
        x = [-t for t in x]
    return lam, x


# --------------------------------------------------------------------------
# Optimizers
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class OptResult:
    x: Vector
    f_value: float
    grad_norm: float
    iterations: int
    converged: bool


def _eval_objective(f: Objective, x: Vector) -> tuple[float, Vector]:
    val, grad = f(list(x))
    if len(grad) != len(x):
        raise ValueError("objective gradient length must match x")
    return float(val), [float(g) for g in grad]


def _validate_run(x0: Vector, max_iter: int) -> None:
    _validate_vector(x0, name="x0")
    if max_iter < 1:
        raise ValueError("max_iter must be >= 1")


def _backtracking(f: Objective, x: Vector, g: Vector, d: Vector, f0: float) -> float:
    """Armijo backtracking: c1=1e-4, shrink 0.5, max 40 halvings. Returns alpha (0.0 if uphill/exhausted)."""
    slope = _dot(g, d)
    if slope >= 0.0:
        return 0.0
    alpha = 1.0
    for _ in range(41):
        trial = [x[i] + alpha * d[i] for i in range(len(x))]
        f_new, _g = _eval_objective(f, trial)
        if f_new <= f0 + 1e-4 * alpha * slope:
            return alpha
        alpha *= 0.5
    return 0.0


def gradient_descent(f: Objective, x0: Vector, lr: float = 0.1, max_iter: int = 1000, tol: float = 1e-8) -> OptResult:
    _validate_run(x0, max_iter)
    if lr <= 0:
        raise ValueError("lr must be positive")
    x = [float(v) for v in x0]
    fval, g = _eval_objective(f, x)
    gn = norm(g)
    it = 0
    while gn >= tol and it < max_iter:
        x = [x[i] - lr * g[i] for i in range(len(x))]
        fval, g = _eval_objective(f, x)
        gn = norm(g)
        it += 1
    return OptResult(x=x, f_value=fval, grad_norm=gn, iterations=it, converged=gn < tol)


def momentum(f: Objective, x0: Vector, lr: float = 0.1, momentum: float = 0.9, max_iter: int = 1000, tol: float = 1e-8) -> OptResult:
    _validate_run(x0, max_iter)
    if lr <= 0:
        raise ValueError("lr must be positive")
    if not (0.0 <= momentum < 1.0):
        raise ValueError("momentum must lie in [0, 1)")
    x = [float(v) for v in x0]
    v = [0.0] * len(x)
    fval, g = _eval_objective(f, x)
    gn = norm(g)
    it = 0
    while gn >= tol and it < max_iter:
        v = [momentum * v[i] + g[i] for i in range(len(x))]
        x = [x[i] - lr * v[i] for i in range(len(x))]
        fval, g = _eval_objective(f, x)
        gn = norm(g)
        it += 1
    return OptResult(x=x, f_value=fval, grad_norm=gn, iterations=it, converged=gn < tol)


def conjugate_gradient(f: Objective, x0: Vector, max_iter: int = 1000, tol: float = 1e-8) -> OptResult:
    """Nonlinear CG with Polak-Ribiere+ and Armijo backtracking."""
    _validate_run(x0, max_iter)
    x = [float(v) for v in x0]
    fval, g = _eval_objective(f, x)
    gn = norm(g)
    d = [-t for t in g]
    it = 0
    while gn >= tol and it < max_iter:
        if _dot(g, d) >= 0:  # not a descent direction -> restart
            d = [-t for t in g]
        alpha = _backtracking(f, x, g, d, fval)
        x_new = [x[i] + alpha * d[i] for i in range(len(x))]
        f_new, g_new = _eval_objective(f, x_new)
        gg = _dot(g, g)
        beta = 0.0
        if gg > 0:
            beta = max(0.0, _dot(g_new, [g_new[i] - g[i] for i in range(len(x))]) / gg)
        d = [-g_new[i] + beta * d[i] for i in range(len(x))]
        x, fval, g = x_new, f_new, g_new
        gn = norm(g)
        it += 1
    return OptResult(x=x, f_value=fval, grad_norm=gn, iterations=it, converged=gn < tol)


def lbfgs(f: Objective, x0: Vector, m: int = 5, max_iter: int = 200, tol: float = 1e-8) -> OptResult:
    """L-BFGS with two-loop recursion and Armijo backtracking."""
    _validate_run(x0, max_iter)
    if m < 1:
        raise ValueError("m must be >= 1")
    x = [float(v) for v in x0]
    fval, g = _eval_objective(f, x)
    gn = norm(g)
    s_hist: list[Vector] = []
    y_hist: list[Vector] = []
    it = 0
    while gn >= tol and it < max_iter:
        # Two-loop recursion: compute direction d = -H g.
        q = list(g)
        alphas: list[float] = []
        for s, y in zip(reversed(s_hist), reversed(y_hist)):
            rho = 1.0 / _dot(y, s)
            a = rho * _dot(s, q)
            alphas.append(a)
            q = [q[i] - a * y[i] for i in range(len(q))]
        if s_hist:
            s_last, y_last = s_hist[-1], y_hist[-1]
            gamma = _dot(s_last, y_last) / _dot(y_last, y_last)
        else:
            gamma = 1.0
        r = [gamma * t for t in q]
        for idx, (s, y) in enumerate(zip(s_hist, y_hist)):
            rho = 1.0 / _dot(y, s)
            a = alphas[len(s_hist) - 1 - idx]
            beta = rho * _dot(y, r)
            r = [r[i] + (a - beta) * s[i] for i in range(len(r))]
        d = [-t for t in r]
        if _dot(g, d) >= 0:
            d = [-t for t in g]
            s_hist.clear()
            y_hist.clear()
        alpha = _backtracking(f, x, g, d, fval)
        x_new = [x[i] + alpha * d[i] for i in range(len(x))]
        f_new, g_new = _eval_objective(f, x_new)
        s_step = [x_new[i] - x[i] for i in range(len(x))]
        y_step = [g_new[i] - g[i] for i in range(len(x))]
        if _dot(s_step, y_step) > 1e-12:
            s_hist.append(s_step)
            y_hist.append(y_step)
            if len(s_hist) > m:
                s_hist.pop(0)
                y_hist.pop(0)
        x, fval, g = x_new, f_new, g_new
        gn = norm(g)
        it += 1
    return OptResult(x=x, f_value=fval, grad_norm=gn, iterations=it, converged=gn < tol)
