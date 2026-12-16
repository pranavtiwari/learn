import random
import unittest

from lz77 import Token, compress, decompress, tokenize


def replay(tokens):
    out = bytearray()
    for tok in tokens:
        out += tok.literals
        for _ in range(tok.match_length):
            out.append(out[-tok.offset])
    return bytes(out)


class TestTokenize(unittest.TestCase):
    def test_empty_and_short(self):
        self.assertEqual(tokenize(b""), [])
        toks = tokenize(b"ab")
        self.assertEqual(replay(toks), b"ab")
        self.assertEqual(toks[-1].offset, 0)

    def test_roundtrip_replay(self):
        rng = random.Random(42)
        samples = [
            b"a" * 1000,
            b"abcabcabcabc" * 40,
            b"hello world, hello world, hello!",
            bytes(rng.randrange(256) for _ in range(500)),
            bytes(rng.choice(b"abcd") for _ in range(2000)),
            b"The quick brown fox jumps over the lazy dog. " * 20,
        ]
        for data in samples:
            with self.subTest(n=len(data)):
                toks = tokenize(data)
                self.assertEqual(replay(toks), data)
                self.assertEqual((toks[-1].offset, toks[-1].match_length), (0, 0))

    def test_offsets_within_window(self):
        data = b"abcd" * 500
        for tok in tokenize(data, window_size=64):
            if tok.match_length:
                self.assertLessEqual(tok.offset, 64)
                self.assertGreaterEqual(tok.match_length, 4)

    def test_overlapping_match_used_for_runs(self):
        toks = tokenize(b"a" * 100)
        matches = [t for t in toks if t.match_length]
        self.assertTrue(matches)
        self.assertTrue(any(t.offset < t.match_length for t in matches))
        self.assertEqual(toks[-1], Token(b"", 0, 0))
        self.assertEqual(decompress(compress(b"a" * 100)), b"a" * 100)

    def test_invalid_params(self):
        with self.assertRaises(ValueError):
            tokenize(b"data", window_size=0)
        with self.assertRaises(ValueError):
            tokenize(b"data", window_size=65536)
        with self.assertRaises(ValueError):
            tokenize(b"data", min_match=3)
        with self.assertRaises(ValueError):
            tokenize(b"data", max_chain=0)
        with self.assertRaises(ValueError):
            tokenize(b"data", min_match=8, max_match=4)


class TestCodec(unittest.TestCase):
    def test_roundtrips(self):
        rng = random.Random(7)
        samples = [
            b"",
            b"x",
            b"xy",
            b"a" * 999,
            b"abc" * 300,
            bytes(range(256)) * 4,
            bytes(rng.randrange(256) for _ in range(1000)),
            (b"pack my box with five dozen liquor jugs! " * 30),
        ]
        for data in samples:
            with self.subTest(n=len(data)):
                self.assertEqual(decompress(compress(data)), data)

    def test_empty_encodes_single_zero_byte(self):
        self.assertEqual(compress(b""), b"\x00")
        self.assertEqual(decompress(b"\x00"), b"")

    def test_repetitive_compresses_well(self):
        data = b"abcd" * 5000
        blob = compress(data)
        self.assertLess(len(blob), len(data) // 10)

    def test_long_literal_run_roundtrips(self):
        # Literal length >= 270 exercises multi-byte 255-chain extension chains.
        data = random.Random(99).randbytes(600)
        toks = tokenize(data)
        self.assertEqual(len(toks), 1)
        self.assertEqual(len(toks[0].literals), 600)
        self.assertEqual(decompress(compress(data)), data)

    def test_length_extension_boundaries(self):
        # Boundary literal lengths around nibble 15 and first 255 extension byte (270 = 15 + 255).
        for lit_len in (14, 15, 16, 269, 270, 271):
            with self.subTest(lit_len=lit_len):
                data = random.Random(500 + lit_len).randbytes(lit_len)
                toks = tokenize(data)
                self.assertEqual(len(toks), 1)
                self.assertEqual(len(toks[0].literals), lit_len)
                self.assertEqual(decompress(compress(data)), data)

        # Boundary match lengths around match_code 15 (19 = 15 + 4) and 270 (274 = 270 + 4).
        for match_len in (18, 19, 20, 273, 274, 275):
            with self.subTest(match_len=match_len):
                seed = random.Random(1000 + match_len).randbytes(match_len)
                data = seed + seed
                toks = tokenize(data)
                self.assertEqual(toks[0].match_length, match_len)
                self.assertEqual(toks[-1], Token(b"", 0, 0))
                self.assertEqual(decompress(compress(data)), data)

    def test_corrupt_inputs(self):
        good = compress(b"hello hello hello")
        bad_blobs = [
            b"",  # empty
            b"\x50he",  # truncated literals (token claims 5)
            b"\x10a\x00",  # truncated offset (1 byte)
            b"\x10a\x00\x00",  # offset 0
            b"\x10a\x05\x00",  # offset beyond output
            b"\xf0",  # truncated literal length extension
            b"\xf0\xff",  # truncated 255-chain literal extension
            b"\x1fA\x01\x00",  # truncated match length extension
            b"\x1fA\x01\x00\xff",  # truncated 255-chain match extension
            b"\x01",  # non-zero low nibble at EOF
            b"\x15a",  # non-zero low nibble at EOF after literal
            good[:-1] if len(good) > 2 else b"\xff",  # truncated tail (missing final literals-only seq)
        ]
        for blob in bad_blobs:
            with self.subTest(blob=blob):
                with self.assertRaises(ValueError):
                    decompress(blob)


if __name__ == "__main__":
    unittest.main()
