import math
import random
import unittest

from transformer import (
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
        for row in pe:
            for val in row:
                self.assertTrue(-1.0 <= val <= 1.0)
        self.assertNotEqual(pe[1], pe[2])


if __name__ == "__main__":
    unittest.main()
