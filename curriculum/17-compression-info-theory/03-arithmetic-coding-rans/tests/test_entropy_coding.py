import math
import random
import unittest
from collections import Counter

from entropy_coding import (
    arithmetic_decode,
    arithmetic_encode,
    cumulative_frequencies,
    ideal_length_bits,
    normalize_frequencies,
    rans_decode,
    rans_encode,
)


class TestNormalize(unittest.TestCase):
    def test_uniform(self):
        self.assertEqual(normalize_frequencies({97: 1, 98: 1}), {97: 2048, 98: 2048})

    def test_sum_and_minimum_one(self):
        rng = random.Random(3)
        for _ in range(25):
            counts = {s: rng.randrange(0, 50) for s in range(20)}
            out = normalize_frequencies(counts)
            present = {s for s, c in counts.items() if c > 0}
            self.assertEqual(set(out), present)
            self.assertEqual(sum(out.values()), 4096)
            self.assertTrue(all(v >= 1 for v in out.values()))

    def test_skew_preserved(self):
        out = normalize_frequencies({97: 900, 98: 100})
        self.assertGreater(out[97] / out[98], 7)

    def test_small_total(self):
        out = normalize_frequencies({97: 3, 98: 1, 99: 1}, total=8)
        self.assertEqual(sum(out.values()), 8)
        self.assertTrue(all(v >= 1 for v in out.values()))

    def test_invalid(self):
        with self.assertRaises(ValueError):
            normalize_frequencies({97: -1})
        with self.assertRaises(ValueError):
            normalize_frequencies({97: 1}, total=0)
        with self.assertRaises(ValueError):
            normalize_frequencies({97: 1}, total=24)  # not a power of two
        with self.assertRaises(ValueError):
            normalize_frequencies({1: 1, 2: 1, 3: 1, 4: 1, 5: 1}, total=4)

    def test_empty(self):
        self.assertEqual(normalize_frequencies({}), {})
        self.assertEqual(normalize_frequencies({97: 0}), {})

    def test_overshoot_trimming(self):
        # 9 rare symbols bump from 0->1 while dominant symbol floors to 15 (9+15=24 > 16).
        counts = {i: 1 for i in range(9)}
        counts[9] = 10000
        out = normalize_frequencies(counts, total=16)
        self.assertEqual(set(out), set(counts))
        self.assertEqual(sum(out.values()), 16)
        self.assertTrue(all(v >= 1 for v in out.values()))
        self.assertEqual(out[9], 7)


class TestCumulativeAndIdeal(unittest.TestCase):
    def test_cumulative(self):
        self.assertEqual(
            cumulative_frequencies({98: 2, 97: 3, 99: 0}), {97: 0, 98: 3}
        )

    def test_ideal(self):
        freqs = {97: 3, 98: 1}
        # data 'aaab': -(3*log2(3/4) + log2(1/4)) ~= 3.245
        self.assertAlmostEqual(
            ideal_length_bits(b"aaab", freqs),
            -(3 * math.log2(0.75) + math.log2(0.25)),
            places=9,
        )
        self.assertEqual(ideal_length_bits(b"", freqs), 0.0)
        with self.assertRaises(ValueError):
            ideal_length_bits(b"ac", freqs)


SAMPLES = [
    b"",
    b"a",
    b"aaaaaaaa",
    b"hello world hello world",
    bytes(range(256)),
    b"\x00" * 500 + b"\x01" * 37 + b"\xff" * 3,
]


def _freqs(data):
    return dict(Counter(data)) or {0: 1}


class TestArithmetic(unittest.TestCase):
    def test_roundtrips(self):
        rng = random.Random(11)
        samples = SAMPLES + [
            bytes(rng.choice(b"ab") for _ in range(300)),
            bytes(rng.randrange(256) for _ in range(400)),
        ]
        for data in samples:
            freqs = _freqs(data)
            with self.subTest(n=len(data)):
                blob = arithmetic_encode(data, freqs)
                self.assertEqual(arithmetic_decode(blob, freqs, len(data)), data)

    def test_close_to_ideal_on_skewed(self):
        data = b"a" * 900 + b"b" * 100
        freqs = _freqs(data)
        blob = arithmetic_encode(data, freqs)
        ideal = ideal_length_bits(data, freqs)
        self.assertLessEqual(len(blob) * 8, ideal + 16)
        self.assertLess(len(blob) * 8, len(data) // 2)  # beats 1 bit/symbol Huffman floor band

    def test_missing_symbol_and_bad_length(self):
        with self.assertRaises(ValueError):
            arithmetic_encode(b"ac", {97: 1, 98: 1})
        with self.assertRaises(ValueError):
            arithmetic_decode(b"\x00", {97: 1}, -1)
        self.assertEqual(arithmetic_decode(b"", {97: 1}, 0), b"")

    def test_total_limit_and_invalid_freqs(self):
        too_big = {97: (1 << 30) + 1}
        with self.assertRaises(ValueError):
            arithmetic_encode(b"a", too_big)
        with self.assertRaises(ValueError):
            arithmetic_decode(b"\x00\x00\x00\x00", too_big, 1)
        for bad_freqs in ({}, {97: 0}, {97: -1, 98: 2}):
            with self.assertRaises(ValueError):
                arithmetic_encode(b"a", bad_freqs)
            with self.assertRaises(ValueError):
                arithmetic_decode(b"\x00\x00\x00\x00", bad_freqs, 1)
        with self.assertRaises(ValueError):
            cumulative_frequencies({97: -1})
        with self.assertRaises(ValueError):
            ideal_length_bits(b"a", {97: -1})


class TestRans(unittest.TestCase):
    def test_roundtrips(self):
        rng = random.Random(13)
        samples = SAMPLES + [
            bytes(rng.choice(b"abcd") for _ in range(500)),
            bytes(rng.randrange(256) for _ in range(300)),
        ]
        for data in samples:
            freqs = _freqs(data)
            with self.subTest(n=len(data)):
                blob = rans_encode(data, freqs)
                self.assertEqual(rans_decode(blob, freqs, len(data)), data)

    def test_empty_encoding_is_state_only(self):
        blob = rans_encode(b"", {97: 1})
        self.assertEqual(len(blob), 4)
        self.assertEqual(rans_decode(blob, {97: 1}, 0), b"")

    def test_close_to_ideal_on_skewed(self):
        data = b"a" * 900 + b"b" * 100
        freqs = _freqs(data)
        blob = rans_encode(data, freqs)
        ideal = ideal_length_bits(data, freqs)
        self.assertLessEqual(len(blob) * 8, ideal + 40)

    def test_truncated_and_missing(self):
        blob = rans_encode(b"hello hello", _freqs(b"hello hello"))
        with self.assertRaises(ValueError):
            rans_decode(blob[:2], _freqs(b"hello hello"), 5)
        with self.assertRaises(ValueError):
            rans_encode(b"ac", {97: 1, 98: 1})
        with self.assertRaises(ValueError):
            rans_decode(blob, _freqs(b"hello hello"), -2)

    def test_single_symbol_and_final_renorm_validation(self):
        # Single-symbol alphabet roundtrip
        single_freqs = {42: 10}
        single_data = b"\x2a" * 50
        single_blob = rans_encode(single_data, single_freqs)
        self.assertEqual(rans_decode(single_blob, single_freqs, len(single_data)), single_data)

        # 1-symbol rare event emits renormalization bytes; truncation & trailing bytes must fail.
        rare_freqs = {97: 1, 98: 4095}
        rare_blob = rans_encode(b"a", rare_freqs)
        self.assertGreater(len(rare_blob), 4)
        self.assertEqual(rans_decode(rare_blob, rare_freqs, 1), b"a")
        with self.assertRaises(ValueError):
            rans_decode(rare_blob[:-1], rare_freqs, 1)
        with self.assertRaises(ValueError):
            rans_decode(rare_blob + b"\x00", rare_freqs, 1)

        # Mid-stream truncation on multi-symbol stream
        msg = b"a" * 200 + b"b" * 30
        msg_freqs = _freqs(msg)
        msg_blob = rans_encode(msg, msg_freqs)
        self.assertGreater(len(msg_blob), 6)
        with self.assertRaises(ValueError):
            rans_decode(msg_blob[:-1], msg_freqs, len(msg))

        # Negative and empty frequencies rejected
        for bad_freqs in ({}, {97: 0}, {97: -1, 98: 2}):
            with self.assertRaises(ValueError):
                rans_encode(b"a", bad_freqs)
            with self.assertRaises(ValueError):
                rans_decode(rare_blob, bad_freqs, 1)


if __name__ == "__main__":
    unittest.main()
