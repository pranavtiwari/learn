"""Tests for lesson 14-05: numerical linear algebra & optimization."""

import math
import unittest

from linalg import (
    NotSPDError,
    SingularMatrixError,
    _backtracking,
    cholesky,
    condition_number,
    conjugate_gradient,
    frob_norm,
    gradient_descent,
    identity,
    jacobi_eigen_symmetric,
    lbfgs,
    lu_decompose,
    lu_solve,
    matmul,
    matvec,
    momentum,
    norm,
    power_iteration,
    qr_decompose,
    residual_max,
    singular_values,
    solve_least_squares,
    solve_linear,
    solve_spd,
    svd_low_rank,
    transpose,
)

C = [1.0, -2.0, 3.0]


def quadratic(x):
    return sum((x[i] - C[i]) ** 2 for i in range(3)), [2.0 * (x[i] - C[i]) for i in range(3)]


def rosenbrock(x):
    # f = (x0-1)^2 + 10*(x1-x0^2)^2, minimizer (1, 1)
    return (x[0] - 1.0) ** 2 + 10.0 * (x[1] - x[0] ** 2) ** 2, [
        2.0 * (x[0] - 1.0) - 40.0 * x[0] * (x[1] - x[0] ** 2),
        20.0 * (x[1] - x[0] ** 2),
    ]


def mat_close(a, b, tol=1e-9):
    return (
        len(a) == len(b)
        and all(len(ra) == len(rb) and all(abs(ra[j] - rb[j]) < tol for j in range(len(ra)))
                for ra, rb in zip(a, b))
    )


class TestBasics(unittest.TestCase):
    def test_transpose_matmul_identity(self):
        self.assertEqual(transpose([[1, 2, 3], [4, 5, 6]]), [[1, 4], [2, 5], [3, 6]])
        self.assertEqual(matmul([[1, 2], [3, 4]], [[5, 6], [7, 8]]), [[19, 22], [43, 50]])
        self.assertEqual(matmul([[1, 2], [3, 4]], identity(2)), [[1, 2], [3, 4]])
        self.assertEqual(identity(3), [[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]])
        self.assertEqual(matvec([[1, 2], [3, 4]], [1, 1]), [3, 7])
        self.assertAlmostEqual(norm([3.0, 4.0]), 5.0)
        self.assertAlmostEqual(frob_norm([[3.0, 4.0]]), 5.0)

    def test_shape_validation(self):
        with self.assertRaises(ValueError):
            matmul([[1, 2]], [[1, 2]])
        with self.assertRaises(ValueError):
            transpose([[1, 2], [3]])  # ragged
        with self.assertRaises(ValueError):
            matvec([[1, 2], [3, 4]], [1.0])
        with self.assertRaises(ValueError):
            identity(0)
        with self.assertRaises(ValueError):
            solve_linear([[1, 2, 3], [4, 5, 6]], [1.0, 2.0])  # non-square


class TestLU(unittest.TestCase):
    def test_solve_known_3x3(self):
        A = [[2.0, 1.0, 1.0], [4.0, -6.0, 0.0], [-2.0, 7.0, 2.0]]
        xtrue = [1.0, 2.0, -1.0]
        b = matvec(A, xtrue)
        x = solve_linear(A, b)
        self.assertLess(residual_max(A, x, b), 1e-9)
        for got, want in zip(x, xtrue):
            self.assertAlmostEqual(got, want, places=8)

    def test_pivoting_required(self):
        # Zero (1,1) entry: elimination without pivoting divides by zero.
        A = [[0.0, 1.0], [1.0, 0.0]]
        x = solve_linear(A, [2.0, 3.0])
        self.assertAlmostEqual(x[0], 3.0, places=9)
        self.assertAlmostEqual(x[1], 2.0, places=9)

    def test_singular_raises(self):
        with self.assertRaises(SingularMatrixError):
            lu_decompose([[1.0, 2.0], [2.0, 4.0]])
        self.assertTrue(issubclass(SingularMatrixError, ValueError))

    def test_pa_equals_lu(self):
        A = [[0.0, 2.0, 1.0], [1.0, 1.0, 0.0], [2.0, -1.0, 3.0]]
        LU, piv = lu_decompose(A)
        n = 3
        L = [[LU[i][j] if j < i else (1.0 if i == j else 0.0) for j in range(n)] for i in range(n)]
        U = [[LU[i][j] if j >= i else 0.0 for j in range(n)] for i in range(n)]
        PA = [list(A[piv[i]]) for i in range(n)]
        self.assertTrue(mat_close(matmul(L, U), PA, tol=1e-9))
        # lu_solve agrees with solve_linear
        b = [1.0, 2.0, 3.0]
        x1 = lu_solve(LU, piv, b)
        self.assertLess(residual_max(A, x1, b), 1e-9)


class TestCholesky(unittest.TestCase):
    def test_spd_reconstruction(self):
        A = [[4.0, 2.0], [2.0, 3.0]]
        L = cholesky(A)
        self.assertAlmostEqual(L[0][0], 2.0, places=12)
        self.assertAlmostEqual(L[1][0], 1.0, places=12)
        self.assertAlmostEqual(L[1][1], math.sqrt(2.0), places=12)
        self.assertEqual(L[0][1], 0.0)  # zeros above diagonal
        self.assertTrue(mat_close(matmul(L, transpose(L)), A, tol=1e-12))

    def test_non_spd_raises(self):
        with self.assertRaises(NotSPDError):
            cholesky([[1.0, 2.0], [2.0, 1.0]])  # indefinite
        self.assertTrue(issubclass(NotSPDError, ValueError))

    def test_asymmetric_raises(self):
        with self.assertRaises(ValueError):
            cholesky([[4.0, 1.0], [2.0, 3.0]])

    def test_solve_spd(self):
        A = [[4.0, 2.0], [2.0, 3.0]]
        xtrue = [1.0, -1.0]
        b = matvec(A, xtrue)
        x = solve_spd(A, b)
        self.assertLess(residual_max(A, x, b), 1e-9)
        with self.assertRaises(NotSPDError):
            solve_spd([[1.0, 2.0], [2.0, 1.0]], [1.0, 1.0])


class TestQRLeastSquares(unittest.TestCase):
    def test_qr_reconstruction(self):
        A = [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]]
        Q, R = qr_decompose(A)
        self.assertEqual((len(Q), len(Q[0])), (3, 2))
        self.assertEqual((len(R), len(R[0])), (2, 2))
        self.assertAlmostEqual(R[1][0], 0.0, places=12)
        QtQ = matmul(transpose(Q), Q)
        self.assertTrue(mat_close(QtQ, identity(2), tol=1e-9))
        self.assertTrue(mat_close(matmul(Q, R), A, tol=1e-9))

    def test_qr_errors(self):
        with self.assertRaises(ValueError):
            qr_decompose([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])  # m < n
        with self.assertRaises(SingularMatrixError):
            qr_decompose([[1.0, 0.0], [2.0, 0.0], [3.0, 0.0]])  # zero column

    def test_least_squares_exact_line(self):
        # y = 1 + 2x exactly at x = 0..3 -> intercept 1, slope 2.
        A = [[1.0, float(x)] for x in range(4)]
        b = [1.0 + 2.0 * x for x in range(4)]
        sol = solve_least_squares(A, b)
        self.assertAlmostEqual(sol[0], 1.0, places=8)
        self.assertAlmostEqual(sol[1], 2.0, places=8)
        self.assertLess(residual_max(A, sol, b), 1e-9)

    def test_least_squares_noisy_overdetermined_normal_equations(self):
        A = [[1.0, float(x)] for x in range(5)]
        b = [1.2, 2.8, 5.3, 6.7, 9.1]
        sol = solve_least_squares(A, b)
        ax = matvec(A, sol)
        resid = [ax[i] - b[i] for i in range(len(b))]
        # Normal equations: A^T (A x - b) == 0
        normal_resid = matvec(transpose(A), resid)
        self.assertLess(norm(normal_resid), 1e-9)


class TestEigenSVD(unittest.TestCase):
    def test_jacobi_eigen(self):
        A = [[2.0, 1.0], [1.0, 2.0]]
        vals, V = jacobi_eigen_symmetric(A)
        self.assertAlmostEqual(vals[0], 3.0, places=8)
        self.assertAlmostEqual(vals[1], 1.0, places=8)
        self.assertGreaterEqual(vals[0], vals[1])  # descending
        D = [[vals[0], 0.0], [0.0, vals[1]]]
        recon = matmul(matmul(V, D), transpose(V))
        self.assertTrue(mat_close(recon, A, tol=1e-9))
        self.assertTrue(mat_close(matmul(transpose(V), V), identity(2), tol=1e-9))

    def test_jacobi_asymmetric_raises(self):
        with self.assertRaises(ValueError):
            jacobi_eigen_symmetric([[1.0, 2.0], [0.0, 1.0]])

    def test_jacobi_3x3_dense_and_tiny_scale(self):
        A3 = [[4.0, 1.0, 2.0], [1.0, 3.0, 1.0], [2.0, 1.0, 5.0]]
        vals3, V3 = jacobi_eigen_symmetric(A3)
        self.assertEqual(len(vals3), 3)
        self.assertTrue(all(vals3[i] >= vals3[i + 1] for i in range(2)))
        D3 = [[vals3[i] if i == j else 0.0 for j in range(3)] for i in range(3)]
        self.assertTrue(mat_close(matmul(matmul(V3, D3), transpose(V3)), A3, tol=1e-9))
        self.assertTrue(mat_close(matmul(transpose(V3), V3), identity(3), tol=1e-9))

        scale = 1e-13
        A_tiny = [[2.0 * scale, 1.0 * scale], [1.0 * scale, 2.0 * scale]]
        vals_t, V_t = jacobi_eigen_symmetric(A_tiny)
        self.assertAlmostEqual(vals_t[0], 3.0 * scale, delta=1e-22)
        self.assertAlmostEqual(vals_t[1], 1.0 * scale, delta=1e-22)
        self.assertTrue(mat_close(matmul(transpose(V_t), V_t), identity(2), tol=1e-9))

    def test_singular_values(self):
        sv = singular_values([[3.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, -2.0]])
        self.assertEqual(len(sv), 3)
        for got, want in zip(sv, [3.0, 2.0, 1.0]):
            self.assertAlmostEqual(got, want, places=9)

        # Tall (3x2) and wide (2x3) matrices must return min(m, n) singular values
        sv_tall = singular_values([[1.0, 0.0], [0.0, 2.0], [0.0, 0.0]])
        self.assertEqual(len(sv_tall), 2)
        self.assertAlmostEqual(sv_tall[0], 2.0, places=9)
        self.assertAlmostEqual(sv_tall[1], 1.0, places=9)

        sv_wide = singular_values([[3.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
        self.assertEqual(len(sv_wide), 2)
        self.assertAlmostEqual(sv_wide[0], 3.0, places=9)
        self.assertAlmostEqual(sv_wide[1], 1.0, places=9)

    def test_svd_low_rank_rank1(self):
        u = [1.0, 2.0, 3.0]
        v = [4.0, -1.0]
        A = [[u[i] * v[j] for j in range(2)] for i in range(3)]
        approx = svd_low_rank(A, 1)
        err = [[A[i][j] - approx[i][j] for j in range(2)] for i in range(3)]
        self.assertLess(frob_norm(err), 1e-9)

    def test_svd_low_rank_diag_and_k_clamp(self):
        A = [[3.0, 0.0], [0.0, 1.0]]
        self.assertTrue(mat_close(svd_low_rank(A, 2), A, tol=1e-9))
        self.assertTrue(mat_close(svd_low_rank(A, 10), A, tol=1e-9))  # clamped
        with self.assertRaises(ValueError):
            svd_low_rank(A, 0)

    def test_power_iteration(self):
        lam, vec = power_iteration([[2.0, 1.0], [1.0, 2.0]])
        self.assertAlmostEqual(lam, 3.0, places=8)
        self.assertAlmostEqual(vec[0], math.sqrt(0.5), places=8)
        self.assertAlmostEqual(vec[1], math.sqrt(0.5), places=8)
        self.assertAlmostEqual(norm(vec), 1.0, places=12)

        # Non-symmetric/unequal-diagonal and orthogonal-trap constant-row-sum matrix
        lam2, vec2 = power_iteration([[3.0, 1.0], [1.0, 1.0]])
        self.assertAlmostEqual(lam2, 2.0 + math.sqrt(2.0), places=7)
        self.assertAlmostEqual(norm(vec2), 1.0, places=12)

        lam3, vec3 = power_iteration([[1.0, -2.0], [-2.0, 1.0]])
        self.assertAlmostEqual(lam3, 3.0, places=8)
        self.assertAlmostEqual(abs(vec3[0]), math.sqrt(0.5), places=8)
        self.assertAlmostEqual(vec3[0], -vec3[1], places=8)

    def test_condition_number(self):
        self.assertAlmostEqual(condition_number(identity(3)), 1.0, places=9)
        self.assertAlmostEqual(condition_number([[1.0, 0.0], [0.0, 100.0]]), 100.0, places=6)
        self.assertAlmostEqual(condition_number([[1.0, 0.0], [0.0, 2.0], [0.0, 0.0]]), 2.0, places=9)
        self.assertAlmostEqual(condition_number([[3.0, 0.0, 0.0], [0.0, 1.0, 0.0]]), 3.0, places=9)
        self.assertEqual(condition_number([[1.0, 2.0], [2.0, 4.0]]), float("inf"))
        s2 = math.sqrt(2.0)
        self.assertEqual(condition_number([[1.0, s2], [s2, 2.0]]), float("inf"))


class TestOptimizers(unittest.TestCase):
    def _check_quadratic(self, result):
        self.assertTrue(result.converged)
        self.assertLess(result.grad_norm, 1e-6)
        for got, want in zip(result.x, C):
            self.assertAlmostEqual(got, want, places=5)

    def test_gradient_descent(self):
        self._check_quadratic(gradient_descent(quadratic, [0.0, 0.0, 0.0], lr=0.1))

    def test_momentum(self):
        self._check_quadratic(momentum(quadratic, [0.0, 0.0, 0.0], lr=0.1, momentum=0.9))

    def test_conjugate_gradient_beats_gd(self):
        gd = gradient_descent(quadratic, [0.0, 0.0, 0.0], lr=0.1)
        cg = conjugate_gradient(quadratic, [0.0, 0.0, 0.0])
        self._check_quadratic(cg)
        # Observed: CG 1 iteration (Armijo alpha=0.5 is the exact step on this
        # isotropic bowl) vs GD 92 iterations; bound 20 is a safe margin.
        self.assertLess(cg.iterations, gd.iterations)
        self.assertLessEqual(cg.iterations, 20)

    def test_conjugate_gradient_anisotropic_bowl(self):
        def aniso(x):
            return 0.5 * (x[0] ** 2 + 100.0 * x[1] ** 2), [x[0], 100.0 * x[1]]

        # kappa = 100: Armijo-backtracking PR+ CG needs ~86 iterations here
        # (plain GD with a stable lr needs ~2000), so give it headroom.
        res = conjugate_gradient(aniso, [10.0, 1.0], max_iter=300, tol=1e-8)
        self.assertTrue(res.converged)
        self.assertLess(res.grad_norm, 1e-8)
        self.assertGreater(res.iterations, 1)  # the PR+ beta recurrence actually ran
        gd = gradient_descent(aniso, [10.0, 1.0], lr=0.01, max_iter=5000, tol=1e-8)
        self.assertLess(res.iterations * 5, gd.iterations)
        self.assertAlmostEqual(res.x[0], 0.0, places=7)
        self.assertAlmostEqual(res.x[1], 0.0, places=7)

    def test_lbfgs_quadratic_and_rosenbrock(self):
        self._check_quadratic(lbfgs(quadratic, [0.0, 0.0, 0.0]))
        # Spec start (-1, 1): one Armijo step (alpha=0.5) lands exactly on
        # (1, 1) because x1 == x0^2 == 1 along the path, so also check the
        # non-degenerate start (-1.2, 1), which takes 25 iterations.
        r = lbfgs(rosenbrock, [-1.0, 1.0], max_iter=200)
        self.assertLess(r.grad_norm, 1e-4)
        r2 = lbfgs(rosenbrock, [-1.2, 1.0], max_iter=200)
        self.assertTrue(r2.converged)
        self.assertLess(r2.grad_norm, 1e-4)
        self.assertAlmostEqual(r2.x[0], 1.0, places=4)
        self.assertAlmostEqual(r2.x[1], 1.0, places=4)

    def test_optimizer_validation(self):
        for fn in (gradient_descent, momentum, conjugate_gradient, lbfgs):
            with self.assertRaises(ValueError):
                fn(quadratic, [0.0, 0.0, 0.0], max_iter=0)
        with self.assertRaises(ValueError):
            momentum(quadratic, [0.0, 0.0, 0.0], momentum=-0.1)
        with self.assertRaises(ValueError):
            momentum(quadratic, [0.0, 0.0, 0.0], momentum=1.0)
        # _backtracking refuses uphill direction (returns 0.0)
        f0, g0 = quadratic([0.0, 0.0, 0.0])
        self.assertEqual(_backtracking(quadratic, [0.0, 0.0, 0.0], g0, g0, f0), 0.0)


if __name__ == "__main__":
    unittest.main()
