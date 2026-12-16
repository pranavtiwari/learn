"""Lesson 14-05: Numerical linear algebra & optimization in pure Python.

Matrices are ``list[list[float]]`` (row-major), vectors are ``list[float]``.
Every public function must validate shapes and raise ``ValueError`` on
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


def _validate_matrix(A: Matrix, *, square: bool = False, name: str = "A") -> tuple[int, int]:
    """Return (rows, cols); raise ValueError if empty/ragged/wrong shape. (Provided.)"""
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


def transpose(A: Matrix) -> Matrix:
    """Return A^T. Raise ValueError on ragged input."""
    raise NotImplementedError("TODO: implement transpose")


def matmul(A: Matrix, B: Matrix) -> Matrix:
    """Return A @ B. Raise ValueError if A's cols != B's rows."""
    raise NotImplementedError("TODO: implement matmul")


def matvec(A: Matrix, x: Vector) -> Vector:
    """Return A @ x. Raise ValueError if len(x) != A's columns."""
    raise NotImplementedError("TODO: implement matvec")


def identity(n: int) -> Matrix:
    """Return the n x n identity. Raise ValueError if n < 1."""
    raise NotImplementedError("TODO: implement identity")


def norm(x: Vector) -> float:
    """Return the L2 norm of x."""
    raise NotImplementedError("TODO: implement norm")


def frob_norm(A: Matrix) -> float:
    """Return the Frobenius norm sqrt(sum of squares of all entries)."""
    raise NotImplementedError("TODO: implement frob_norm")


def residual_max(A: Matrix, x: Vector, b: Vector) -> float:
    """Return max_i |(A x - b)_i| (shape-validated)."""
    raise NotImplementedError("TODO: implement residual_max")


def lu_decompose(A: Matrix) -> tuple[Matrix, list[int]]:
    """Combined LU (unit L below diagonal, U on/above) with partial pivoting.

    piv[i] = original row index now at position i, so PA = LU with the
    permutation applied to a vector as Pb = [b[piv[i]]].
    Raise SingularMatrixError if the best pivot in a column has abs < 1e-12.
    Raise ValueError if A is not square/rectangular.
    """
    raise NotImplementedError("TODO: implement lu_decompose")


def lu_solve(LU: Matrix, piv: Sequence[int], b: Vector) -> Vector:
    """Solve A x = b from lu_decompose output via forward/back substitution."""
    raise NotImplementedError("TODO: implement lu_solve")


def solve_linear(A: Matrix, b: Vector) -> Vector:
    """Solve A x = b via LU with partial pivoting."""
    raise NotImplementedError("TODO: implement solve_linear")


def cholesky(A: Matrix) -> Matrix:
    """Lower-triangular L (zeros above diagonal) with A = L L^T.

    Raise ValueError if A is non-square or asymmetric (|a_ij - a_ji| > 1e-9).
    Raise NotSPDError if any diagonal pivot is <= 0.
    """
    raise NotImplementedError("TODO: implement cholesky")


def solve_spd(A: Matrix, b: Vector) -> Vector:
    """Solve A x = b for symmetric positive definite A via Cholesky."""
    raise NotImplementedError("TODO: implement solve_spd")


def qr_decompose(A: Matrix) -> tuple[Matrix, Matrix]:
    """Q (m x n, orthonormal columns), R (n x n upper) with A = Q R.

    Use modified Gram-Schmidt. Raise ValueError if m < n.
    Raise SingularMatrixError on a (near-)zero column.
    """
    raise NotImplementedError("TODO: implement qr_decompose")


def solve_least_squares(A: Matrix, b: Vector) -> Vector:
    """Least-squares solution of min ||A x - b|| via QR: x = R^-1 Q^T b."""
    raise NotImplementedError("TODO: implement solve_least_squares")


def jacobi_eigen_symmetric(A: Matrix) -> tuple[list[float], Matrix]:
    """Cyclic Jacobi rotations until off-diagonal Frobenius norm < 1e-12
    (max 100 sweeps). Return (eigenvalues sorted descending, V) with
    eigenvectors as COLUMNS of V in the same order: A ~= V diag(vals) V^T.
    Raise ValueError if A is non-square or asymmetric.
    """
    raise NotImplementedError("TODO: implement jacobi_eigen_symmetric")


def singular_values(A: Matrix) -> list[float]:
    """Singular values (descending) via the smaller Gram matrix (A @ A^T if m <= n else A^T @ A)."""
    raise NotImplementedError("TODO: implement singular_values")


def svd_low_rank(A: Matrix, k: int) -> Matrix:
    """Best rank-k approximation sum_{i<k, sigma_i>1e-12} sigma_i outer(u_i, v_i).

    Via the eigendecomposition of A A^T, with v_i = A^T u_i / sigma_i.
    Raise ValueError if k < 1; clamp k to min(m, n).
    """
    raise NotImplementedError("TODO: implement svd_low_rank")


def power_iteration(A: Matrix, n_iter: int = 200, tol: float = 1e-10) -> tuple[float, Vector]:
    """Dominant eigenpair: start from normalized [1, 2, ..., n] (deterministic),
    Rayleigh quotient lambda = x^T A x, residual convergence break.
    Return (lambda, unit eigenvector) with the largest-|component| entry
    normalized to be positive.
    """
    raise NotImplementedError("TODO: implement power_iteration")


def condition_number(A: Matrix) -> float:
    """sigma_max / sigma_min via singular_values; inf if sigma_min <= 1e-12 * sigma_max."""
    raise NotImplementedError("TODO: implement condition_number")


@dataclass(frozen=True)
class OptResult:
    x: Vector
    f_value: float
    grad_norm: float
    iterations: int
    converged: bool


def _backtracking(f: Objective, x: Vector, g: Vector, d: Vector, f0: float) -> float:
    """Armijo backtracking (c1=1e-4, shrink 0.5, max 40 halvings). Return alpha."""
    raise NotImplementedError("TODO: implement _backtracking")


def gradient_descent(f: Objective, x0: Vector, lr: float = 0.1, max_iter: int = 1000, tol: float = 1e-8) -> OptResult:
    """Fixed-step gradient descent; converged when grad_norm < tol. max_iter >= 1."""
    raise NotImplementedError("TODO: implement gradient_descent")


def momentum(f: Objective, x0: Vector, lr: float = 0.1, momentum: float = 0.9, max_iter: int = 1000, tol: float = 1e-8) -> OptResult:
    """Heavy-ball: v = momentum*v + g; x -= lr*v. max_iter >= 1."""
    raise NotImplementedError("TODO: implement momentum")


def conjugate_gradient(f: Objective, x0: Vector, max_iter: int = 1000, tol: float = 1e-8) -> OptResult:
    """Nonlinear CG, Polak-Ribiere+ with Armijo backtracking; restart to -g
    when the direction is not a descent direction. max_iter >= 1."""
    raise NotImplementedError("TODO: implement conjugate_gradient")


def lbfgs(f: Objective, x0: Vector, m: int = 5, max_iter: int = 200, tol: float = 1e-8) -> OptResult:
    """L-BFGS (memory m) via two-loop recursion + Armijo backtracking. max_iter >= 1."""
    raise NotImplementedError("TODO: implement lbfgs")
