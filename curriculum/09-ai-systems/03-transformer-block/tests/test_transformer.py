import math
import random
import unittest

from transformer import (
    FeedForward,
    MultiHeadAttention,
    TransformerBlock,
    gelu,
    layer_norm,
    matmul,
    scaled_dot_product_attention,
    sinusoidal_positional_encoding,
    softmax_rows,
    transpose,
)


class TestTransformerBlock(unittest.TestCase):
    def test_linear_algebra_layernorm_and_gelu(self) -> None:
        a = [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]
        b = [[7.0, 8.0], [9.0, 10.0], [11.0, 12.0]]
        self.assertEqual(matmul(a, b), [[58.0, 64.0], [139.0, 154.0]])
        self.assertEqual(transpose(a), [[1.0, 4.0], [2.0, 5.0], [3.0, 6.0]])

        with self.assertRaises(ValueError):
            matmul([[1.0, 2.0]], [[1.0, 2.0]])

        # LayerNorm produces zero mean and unit variance before affine transform
        ln = layer_norm([[1.0, 2.0, 3.0, 4.0]], [1.0] * 4, [0.0] * 4, eps=0.0)
        mean = sum(ln[0]) / 4.0
        var = sum((v - mean) ** 2 for v in ln[0]) / 4.0
        self.assertAlmostEqual(mean, 0.0, places=9)
        self.assertAlmostEqual(var, 1.0, places=9)

        # LayerNorm with non-trivial gamma and beta
        gamma = [2.0, -3.0, 0.5, 4.0]
        beta = [1.0, -2.0, 3.0, 0.5]
        ln_affine = layer_norm([[1.0, 2.0, 3.0, 4.0]], gamma, beta, eps=0.0)
        for j in range(4):
            self.assertAlmostEqual(ln_affine[0][j], gamma[j] * ln[0][j] + beta[j], places=9)

        # Degenerate LayerNorm parameters raise ValueError
        with self.assertRaises(ValueError):
            layer_norm([[1.0, 2.0]], [1.0, 1.0], [0.0, 0.0], eps=-1e-5)
        with self.assertRaises(ValueError):
            layer_norm([[2.0, 2.0]], [1.0, 1.0], [0.0, 0.0], eps=0.0)

        # GELU checks
        self.assertAlmostEqual(gelu(0.0), 0.0, places=9)
        self.assertAlmostEqual(gelu(1.0), 0.841344746, places=6)
        self.assertLess(gelu(-1.0), 0.0)

        # Softmax stability with -inf mask
        sm = softmax_rows([[1000.0, 1000.0, -math.inf]])
        self.assertAlmostEqual(sm[0][0], 0.5, places=9)
        self.assertAlmostEqual(sm[0][1], 0.5, places=9)
        self.assertEqual(sm[0][2], 0.0)

    def test_scaled_dot_product_attention_and_causal_mask(self) -> None:
        q = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [1.0, 1.0, 0.0, 0.0]]
        k = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0]]
        v = [[10.0, 0.0], [0.0, 20.0], [5.0, 5.0]]

        out, weights = scaled_dot_product_attention(q, k, v, causal=True)
        self.assertEqual(len(out), 3)
        self.assertEqual(len(out[0]), 2)

        # Row 0 can only attend to token 0 -> weight [1.0, 0.0, 0.0], out[0] == v[0]
        self.assertAlmostEqual(weights[0][0], 1.0, places=9)
        self.assertEqual(weights[0][1], 0.0)
        self.assertEqual(weights[0][2], 0.0)
        self.assertAlmostEqual(out[0][0], 10.0, places=9)
        self.assertAlmostEqual(out[0][1], 0.0, places=9)

        # Row 1 attends to [0, 1] with scores [0, 1/sqrt(4)=0.5]; future token 2 is strictly 0.0
        self.assertEqual(weights[1][2], 0.0)
        e0, e1 = math.exp(0.0), math.exp(0.5)
        self.assertAlmostEqual(weights[1][0], e0 / (e0 + e1), places=9)
        self.assertAlmostEqual(weights[1][1], e1 / (e0 + e1), places=9)

        for row in weights:
            self.assertAlmostEqual(sum(row), 1.0, places=9)

        # Quantitative verification for bidirectional attention (causal=False)
        out_bi, weights_bi = scaled_dot_product_attention(q, k, v, causal=False)
        # Row 0 has dot products [1.0, 0.0, 0.0] / sqrt(4) = [0.5, 0.0, 0.0]
        b0, b1, b2 = math.exp(0.5), math.exp(0.0), math.exp(0.0)
        denom0 = b0 + b1 + b2
        self.assertAlmostEqual(weights_bi[0][0], b0 / denom0, places=9)
        self.assertAlmostEqual(weights_bi[0][1], b1 / denom0, places=9)
        self.assertAlmostEqual(weights_bi[0][2], b2 / denom0, places=9)
        self.assertAlmostEqual(
            out_bi[0][0],
            (b0 * 10.0 + b1 * 0.0 + b2 * 5.0) / denom0,
            places=9,
        )
        self.assertAlmostEqual(
            out_bi[0][1],
            (b0 * 0.0 + b1 * 20.0 + b2 * 5.0) / denom0,
            places=9,
        )

        # Degenerate d_k == 0 raises ValueError
        with self.assertRaises(ValueError):
            scaled_dot_product_attention([[]], [[]], [[1.0]], causal=True)

    def test_causal_non_leakage_invariance_across_transformer_stack(self) -> None:
        rng = random.Random(7)
        x = [[rng.gauss(0.0, 1.0) for _ in range(16)] for _ in range(6)]

        blocks = [TransformerBlock(d_model=16, n_heads=4, seed=i * 10) for i in range(3)]

        def run_stack(inp: list[list[float]], causal: bool) -> list[list[float]]:
            h = inp
            for blk in blocks:
                h = blk.forward(h, causal=causal)
            return h

        baseline_causal = run_stack(x, causal=True)

        # Corrupt future tokens x[3:] drastically; prefixes 0, 1, 2 MUST remain bit-for-bit identical!
        corrupted = [list(row) for row in x]
        for t in range(3, 6):
            corrupted[t] = [val * 50.0 + 123.0 for val in corrupted[t]]

        after_causal = run_stack(corrupted, causal=True)
        for t in range(3):
            for j in range(16):
                self.assertAlmostEqual(
                    baseline_causal[t][j],
                    after_causal[t][j],
                    places=12,
                    msg=f"Future token leaked into causal position {t}, dim {j}!",
                )

        # In bidirectional mode (causal=False), modifying token 5 MUST affect token 0
        baseline_bidir = run_stack(x, causal=False)
        after_bidir = run_stack(corrupted, causal=False)
        diff = sum(abs(a - b) for a, b in zip(baseline_bidir[0], after_bidir[0]))
        self.assertGreater(diff, 1e-4, "Bidirectional attention should attend to future tokens")

    def test_multi_head_attention_and_residual_identity(self) -> None:
        with self.assertRaises(ValueError):
            MultiHeadAttention(d_model=10, n_heads=3)

        mha = MultiHeadAttention(d_model=8, n_heads=2, seed=42)
        x = [[float(t + j) * 0.1 for j in range(8)] for t in range(4)]
        out, head_weights = mha.forward(x, causal=True)
        self.assertEqual(len(head_weights), 2)
        self.assertEqual(len(out), 4)
        self.assertEqual(len(out[0]), 8)
        for hw in head_weights:
            for row in hw:
                self.assertAlmostEqual(sum(row), 1.0, places=9)

        # Zeroing output projections reduces TransformerBlock to pure residual identity f(x) == x
        block = TransformerBlock(d_model=8, n_heads=2, seed=99)
        block.attn.w_o = [[0.0] * 8 for _ in range(8)]
        block.ffn.w2 = [[0.0] * 8 for _ in range(block.ffn.d_ff)]
        block.ffn.b2 = [0.0] * 8
        y = block.forward(x, causal=True)
        for r_in, r_out in zip(x, y):
            for a, b in zip(r_in, r_out):
                self.assertAlmostEqual(a, b, places=12)

    def test_sinusoidal_positional_encoding(self) -> None:
        pe = sinusoidal_positional_encoding(seq_len=5, d_model=8)
        self.assertEqual(len(pe), 5)
        self.assertEqual(len(pe[0]), 8)
        # At pos=0: sin(0) == 0.0 on even dims, cos(0) == 1.0 on odd dims
        self.assertEqual(pe[0], [0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0])
        # At pos=1: exact sinusoidal frequencies
        for i in range(8):
            angle = 1.0 / (10000.0 ** ((2 * (i // 2)) / 8))
            expected = math.sin(angle) if i % 2 == 0 else math.cos(angle)
            self.assertAlmostEqual(pe[1][i], expected, places=9)
        for row in pe:
            for val in row:
                self.assertTrue(-1.0 <= val <= 1.0)
        self.assertNotEqual(pe[1], pe[2])

    def test_feedforward_and_degenerate_dims(self) -> None:
        for bad_d in (0, -4):
            with self.assertRaises(ValueError):
                MultiHeadAttention(d_model=bad_d, n_heads=2)
            with self.assertRaises(ValueError):
                FeedForward(d_model=bad_d, d_ff=8)
            with self.assertRaises(ValueError):
                TransformerBlock(d_model=bad_d, n_heads=2)
        with self.assertRaises(ValueError):
            FeedForward(d_model=4, d_ff=0)
        with self.assertRaises(ValueError):
            TransformerBlock(d_model=4, n_heads=2, d_ff=-2)

        ffn = FeedForward(d_model=2, d_ff=3, seed=0)
        ffn.w1 = [[1.0, -1.0, 0.5], [0.0, 2.0, -1.5]]
        ffn.b1 = [0.5, -0.5, 1.0]
        ffn.w2 = [[2.0, -1.0], [1.0, 0.5], [-0.5, 3.0]]
        ffn.b2 = [0.25, -0.75]
        x = [[1.0, 0.5], [-1.0, 2.0]]
        out = ffn.forward(x)
        for row_x, row_out in zip(x, out):
            h0 = gelu(row_x[0] * 1.0 + row_x[1] * 0.0 + 0.5)
            h1 = gelu(row_x[0] * -1.0 + row_x[1] * 2.0 - 0.5)
            h2 = gelu(row_x[0] * 0.5 + row_x[1] * -1.5 + 1.0)
            exp0 = h0 * 2.0 + h1 * 1.0 + h2 * -0.5 + 0.25
            exp1 = h0 * -1.0 + h1 * 0.5 + h2 * 3.0 - 0.75
            self.assertAlmostEqual(row_out[0], exp0, places=9)
            self.assertAlmostEqual(row_out[1], exp1, places=9)

    def test_mha_distinct_head_slicing(self) -> None:
        mha = MultiHeadAttention(d_model=4, n_heads=2, seed=1)
        # Identity projections so Q = K = V = x and output = concat(head0, head1)
        eye = [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
        mha.w_q = [list(r) for r in eye]
        mha.w_k = [list(r) for r in eye]
        mha.w_v = [list(r) for r in eye]
        mha.w_o = [list(r) for r in eye]
        x = [
            [1.0, 0.0, 0.0, 5.0],
            [0.0, 2.0, 3.0, 0.0],
            [1.0, 1.0, -1.0, 2.0],
        ]
        out, head_weights = mha.forward(x, causal=True)
        h0_expected_out, h0_expected_w = scaled_dot_product_attention(
            [r[:2] for r in x], [r[:2] for r in x], [r[:2] for r in x], causal=True
        )
        h1_expected_out, h1_expected_w = scaled_dot_product_attention(
            [r[2:] for r in x], [r[2:] for r in x], [r[2:] for r in x], causal=True
        )
        self.assertNotEqual(h0_expected_w, h1_expected_w)
        for t in range(len(x)):
            for j in range(len(x)):
                self.assertAlmostEqual(head_weights[0][t][j], h0_expected_w[t][j], places=9)
                self.assertAlmostEqual(head_weights[1][t][j], h1_expected_w[t][j], places=9)
            for j in range(2):
                self.assertAlmostEqual(out[t][j], h0_expected_out[t][j], places=9)
                self.assertAlmostEqual(out[t][2 + j], h1_expected_out[t][j], places=9)


if __name__ == "__main__":
    unittest.main()
