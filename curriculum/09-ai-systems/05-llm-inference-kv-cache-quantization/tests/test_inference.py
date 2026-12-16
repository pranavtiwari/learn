"""Tests for Lesson 09-05: KV cache parity, sampling, INT8 bounds."""

from __future__ import annotations

import math
import random
import unittest

from inference import (
    CachedDecoder,
    KVCache,
    attention_step,
    decode_uncached,
    dequantize_int8,
    generate_cached,
    matvec,
    quantize_symmetric_int8,
    quantized_matvec,
    sample_token,
    softmax,
)


def make_model(seed: int = 7, d: int = 4, vocab: int = 6):
    rng = random.Random(seed)

    def mat(rows, cols):
        return [[rng.uniform(-1, 1) for _ in range(cols)] for _ in range(rows)]

    embed = mat(vocab, d)
    return embed, mat(d, d), mat(d, d), mat(d, d), mat(d, d)


class TestSoftmaxAndMatvec(unittest.TestCase):
    def test_softmax_stable_and_normalized(self):
        p = softmax([1000.0, 1001.0, 999.0])
        self.assertAlmostEqual(sum(p), 1.0, places=12)
        self.assertGreater(p[1], p[0])
        self.assertGreater(p[0], p[2])
        with self.assertRaises(ValueError):
            softmax([])
        with self.assertRaises(ValueError):
            softmax([float("nan")])

    def test_matvec_and_errors(self):
        self.assertEqual(matvec([[1, 2], [3, 4]], [5, 6]), [17, 39])
        with self.assertRaises(ValueError):
            matvec([[1, 2]], [1])
        with self.assertRaises(ValueError):
            matvec([[1], [1, 2]], [1])


class TestSampling(unittest.TestCase):
    def test_greedy_and_ties(self):
        self.assertEqual(sample_token([1.0, 3.0, 3.0], temperature=0), 1)
        self.assertEqual(sample_token([-5.0], temperature=0), 0)

    def test_topk1_equals_argmax(self):
        logits = [0.1, 2.0, -1.0, 2.0]
        for seed in range(5):
            self.assertEqual(
                sample_token(logits, temperature=1.0, top_k=1, rng=random.Random(seed)), 1
            )

    def test_topk_support_and_seeded_reproducibility(self):
        logits = [10.0, 0.0, -10.0, 5.0]
        seen = set()
        for seed in range(50):
            tok = sample_token(logits, top_k=2, rng=random.Random(seed))
            self.assertIn(tok, {0, 3})
            seen.add(tok)
        a = [sample_token(logits, rng=random.Random(42)) for _ in range(1)]
        b = [sample_token(logits, rng=random.Random(42)) for _ in range(1)]
        self.assertEqual(a, b)
        self.assertTrue(seen)

    def test_topp_nucleus(self):
        # One dominant token: nucleus at p=0.5 is just that token.
        for seed in range(10):
            self.assertEqual(
                sample_token([20.0, 0.0, 0.0], top_p=0.5, rng=random.Random(seed)), 0
            )
        # Uniform: p=0.5 nucleus is first two tokens (ties by index).
        for seed in range(20):
            self.assertIn(
                sample_token([0.0, 0.0, 0.0, 0.0], top_p=0.5, rng=random.Random(seed)),
                {0, 1},
            )
        # top_p=1 keeps full support reachable.
        seen = {
            sample_token([0.0, 0.0, 0.0], top_p=1.0, rng=random.Random(s))
            for s in range(60)
        }
        self.assertEqual(seen, {0, 1, 2})

    def test_temperature_flattens(self):
        logits = [0.0, 10.0]
        hot = {
            sample_token(logits, temperature=100.0, rng=random.Random(s))
            for s in range(60)
        }
        self.assertEqual(hot, {0, 1})

    def test_sample_errors(self):
        with self.assertRaises(ValueError):
            sample_token([])
        with self.assertRaises(ValueError):
            sample_token([1.0], temperature=-1)
        with self.assertRaises(ValueError):
            sample_token([1.0], top_k=0)
        with self.assertRaises(ValueError):
            sample_token([1.0], top_p=0)
        with self.assertRaises(ValueError):
            sample_token([1.0], top_p=1.5)
        with self.assertRaises(ValueError):
            sample_token([float("inf")])


class TestKVCacheAndAttention(unittest.TestCase):
    def test_cache_evicts_oldest(self):
        c = KVCache(2, 2)
        self.assertEqual(c.append([1, 0], [10, 0]), 0)
        self.assertEqual(c.append([0, 1], [0, 10]), 1)
        c.append([1, 1], [5, 5])
        self.assertEqual(len(c), 2)
        self.assertEqual(c.keys(), [[0, 1], [1, 1]])
        with self.assertRaises(ValueError):
            c.append([1], [1, 2])
        with self.assertRaises(ValueError):
            KVCache(0, 2)

    def test_attention_weights_sum_and_uniform(self):
        out, w = attention_step([1.0, 0.0], [[1.0, 0.0], [1.0, 0.0]], [[2.0, 0.0], [4.0, 0.0]])
        self.assertAlmostEqual(sum(w), 1.0, places=12)
        self.assertAlmostEqual(out[0], 3.0, places=12)
        with self.assertRaises(ValueError):
            attention_step([1.0], [], [])


class TestKVCacheParity(unittest.TestCase):
    def test_cached_matches_uncached_every_position(self):
        embed, Wq, Wk, Wv, Wo = make_model()
        tokens = [1, 3, 0, 5, 2, 4, 1, 0]
        naive = decode_uncached(tokens, embed, Wq, Wk, Wv, Wo)
        dec = CachedDecoder(embed, Wq, Wk, Wv, Wo, max_len=64)
        for i, tok in enumerate(tokens):
            got = dec.step(tok)
            self.assertEqual(dec.cache_len, i + 1)
            self.assertEqual(len(got), len(naive[i]))
            for a, b in zip(got, naive[i]):
                self.assertAlmostEqual(a, b, places=9)

    def test_prefix_independence_and_reset(self):
        embed, Wq, Wk, Wv, Wo = make_model(seed=3)
        tokens = [2, 2, 4]
        dec = CachedDecoder(embed, Wq, Wk, Wv, Wo)
        first = [dec.step(t) for t in tokens]
        dec.reset()
        self.assertEqual(dec.cache_len, 0)
        again = [dec.step(t) for t in tokens]
        for a, b in zip(first, again):
            for x, y in zip(a, b):
                self.assertAlmostEqual(x, y, places=12)
        # Causal: changing a later token must not change earlier logits.
        dec.reset()
        alt = [dec.step(t) for t in [2, 2, 5]]
        for x, y in zip(first[0], alt[0]):
            self.assertAlmostEqual(x, y, places=12)
        for x, y in zip(first[1], alt[1]):
            self.assertAlmostEqual(x, y, places=12)
        self.assertTrue(any(abs(x - y) > 1e-9 for x, y in zip(first[2], alt[2])))

    def test_generate_greedy_matches_naive_argmax(self):
        embed, Wq, Wk, Wv, Wo = make_model(seed=11)
        prompt = [1, 2]
        out = generate_cached(embed, Wq, Wk, Wv, Wo, prompt, 5, temperature=0)
        self.assertEqual(out[:2], prompt)
        self.assertEqual(len(out), 7)
        # Verify each greedy choice against the uncached reference.
        for pos in range(2, 7):
            logits = decode_uncached(out[:pos], embed, Wq, Wk, Wv, Wo)[-1]
            self.assertEqual(out[pos], max(range(len(logits)), key=lambda i: (logits[i], -i)))

    def test_generate_seeded_reproducible(self):
        embed, Wq, Wk, Wv, Wo = make_model(seed=5)
        a = generate_cached(embed, Wq, Wk, Wv, Wo, [0], 6, temperature=0.8, top_p=0.9, seed=123)
        b = generate_cached(embed, Wq, Wk, Wv, Wo, [0], 6, temperature=0.8, top_p=0.9, seed=123)
        self.assertEqual(a, b)

    def test_decoder_errors(self):
        embed, Wq, Wk, Wv, Wo = make_model()
        dec = CachedDecoder(embed, Wq, Wk, Wv, Wo)
        with self.assertRaises(ValueError):
            dec.step(999)
        with self.assertRaises(ValueError):
            dec.step(-1)
        with self.assertRaises(ValueError):
            decode_uncached([], embed, Wq, Wk, Wv, Wo)
        with self.assertRaises(ValueError):
            CachedDecoder(embed, [[1.0]], Wk, Wv, Wo)


class TestINT8Quantization(unittest.TestCase):
    def test_error_bound_per_element(self):
        rng = random.Random(42)
        matrix = [[rng.uniform(-3, 3) for _ in range(8)] for _ in range(5)]
        q, scales = quantize_symmetric_int8(matrix)
        for row_q, row_s in zip(q, scales):
            for v in row_q:
                self.assertTrue(-127 <= v <= 127)
        deq = dequantize_int8(q, scales)
        for orig_row, deq_row, s in zip(matrix, deq, scales):
            for o, d in zip(orig_row, deq_row):
                self.assertLessEqual(abs(o - d), s / 2 + 1e-12)

    def test_zero_row_and_exact_multiples(self):
        q, scales = quantize_symmetric_int8([[0.0, 0.0], [127.0, -127.0]])
        self.assertEqual(q[0], [0, 0])
        self.assertEqual(scales[0], 1.0)
        self.assertEqual(q[1], [127, -127])
        self.assertEqual(dequantize_int8(q, scales)[1], [127.0, -127.0])

    def test_quantized_matvec_bound_vs_float(self):
        rng = random.Random(9)
        matrix = [[rng.uniform(-2, 2) for _ in range(6)] for _ in range(4)]
        vec = [rng.uniform(-1, 1) for _ in range(6)]
        q, scales = quantize_symmetric_int8(matrix)
        exact_q = matvec(dequantize_int8(q, scales), vec)
        got = quantized_matvec(q, scales, vec)
        for a, b in zip(got, exact_q):
            self.assertAlmostEqual(a, b, places=12)
        ref = matvec(matrix, vec)
        l1 = sum(abs(x) for x in vec)
        for i, (a, b) in enumerate(zip(got, ref)):
            self.assertLessEqual(abs(a - b), scales[i] / 2 * l1 + 1e-9)

    def test_quantization_errors(self):
        with self.assertRaises(ValueError):
            quantize_symmetric_int8([])
        with self.assertRaises(ValueError):
            quantize_symmetric_int8([[1.0], [1.0, 2.0]])
        with self.assertRaises(ValueError):
            dequantize_int8([[128]], [1.0])
        with self.assertRaises(ValueError):
            dequantize_int8([[1]], [0.0])
        with self.assertRaises(ValueError):
            dequantize_int8([[1]], [1.0, 2.0])
        with self.assertRaises(ValueError):
            quantized_matvec([[1, 2]], [1.0], [1.0])


if __name__ == "__main__":
    unittest.main()
