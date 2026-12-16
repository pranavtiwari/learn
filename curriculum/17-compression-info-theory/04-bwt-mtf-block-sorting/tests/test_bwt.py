import random
import struct
import unittest

from bwt import (
    bwt_decode,
    bwt_encode,
    compress,
    decompress,
    mtf_decode,
    mtf_encode,
    rle_decode,
    rle_encode,
)


class TestBwt(unittest.TestCase):
    def test_known_vectors(self):
        self.assertEqual(bwt_encode(b"banana"), (b"nnbaaa", 3))
        self.assertEqual(bwt_encode(b"mississippi"), (b"pssmipissii", 4))
        self.assertEqual(bwt_encode(b""), (b"", 0))
        self.assertEqual(bwt_encode(b"aaaa"), (b"aaaa", 0))

    def test_roundtrips(self):
        rng = random.Random(5)
        samples = [
            b"",
            b"x",
            b"banana",
            b"aaaaabaaaaa",
            bytes(range(256)),
            bytes(rng.choice(b"abcde") for _ in range(300)),
            b"the quick brown fox jumps over the lazy dog " * 5,
        ]
        for data in samples:
            with self.subTest(n=len(data)):
                last, primary = bwt_encode(data)
                self.assertEqual(sorted(last), sorted(data))  # permutation
                self.assertEqual(bwt_decode(last, primary), data)

    def test_decode_invalid_primary(self):
        with self.assertRaises(ValueError):
            bwt_decode(b"banana", 6)
        with self.assertRaises(ValueError):
            bwt_decode(b"banana", -1)
        with self.assertRaises(ValueError):
            bwt_decode(b"", 1)
        self.assertEqual(bwt_decode(b"", 0), b"")


class TestMtf(unittest.TestCase):
    def test_known_vectors(self):
        self.assertEqual(mtf_encode(b"banana"), [98, 98, 110, 1, 1, 1])
        self.assertEqual(mtf_encode(b"aaaa"), [97, 0, 0, 0])
        self.assertEqual(mtf_encode(b""), [])

    def test_roundtrips(self):
        rng = random.Random(9)
        for data in [bytes(range(256)), b"abcabcabc", bytes(rng.randrange(256) for _ in range(200))]:
            self.assertEqual(mtf_decode(mtf_encode(data)), data)

    def test_invalid_index(self):
        with self.assertRaises(ValueError):
            mtf_decode([256])
        with self.assertRaises(ValueError):
            mtf_decode([-1])


class TestRle(unittest.TestCase):
    def test_roundtrips(self):
        samples = [
            [],
            [0],
            [0, 0, 0],
            [5, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0],
            [255] + [0] * 100 + [1],
            list(range(256)),
        ]
        for indices in samples:
            self.assertEqual(rle_decode(rle_encode(indices)), indices)

    def test_run_lengths(self):
        for z in range(1, 40):
            tokens = rle_encode([0] * z)
            self.assertTrue(all(t in (0, 1) for t in tokens))
            self.assertEqual(rle_decode(tokens), [0] * z)

    def test_known_bijective_vectors(self):
        self.assertEqual(rle_encode([0]), [0])
        self.assertEqual(rle_encode([0, 0]), [1])
        self.assertEqual(rle_encode([0, 0, 0]), [0, 0])
        self.assertEqual(rle_encode([0, 0, 0, 0]), [1, 0])
        self.assertEqual(rle_encode([0, 0, 0, 0, 0]), [0, 1])
        self.assertEqual(rle_encode([0, 0, 0, 0, 0, 0]), [1, 1])
        self.assertEqual(rle_encode([0, 1, 0, 0, 255]), [0, 2, 1, 256])

    def test_invalid(self):
        with self.assertRaises(ValueError):
            rle_encode([256])
        with self.assertRaises(ValueError):
            rle_decode([257])
        with self.assertRaises(ValueError):
            rle_decode([-1])
        with self.assertRaises(ValueError):
            rle_decode([0] * 30)


class TestPipeline(unittest.TestCase):
    def test_roundtrips(self):
        rng = random.Random(21)
        samples = [
            b"",
            b"a",
            b"banana",
            b"\x00" * 500,
            bytes(range(256)),
            bytes(range(256)) * 3,
            b"a" * 500,
            b"abcabcabc" * 50,
            bytes(rng.randrange(256) for _ in range(400)),
            b"Lorem ipsum dolor sit amet, consectetur adipiscing elit. " * 10,
        ]
        for data in samples:
            with self.subTest(n=len(data)):
                self.assertEqual(decompress(compress(data)), data)

    def test_text_compresses(self):
        data = b"the quick brown fox jumps over the lazy dog. " * 40
        self.assertLess(len(compress(data)), len(data))

    def test_corrupt(self):
        good = compress(b"hello hello hello, world world")
        with self.assertRaises(ValueError):
            decompress(b"")
        with self.assertRaises(ValueError):
            decompress(good[:100])
        with self.assertRaises(ValueError):
            decompress(good[: len(good) - 2])

        # Bad token_count == 0 headers
        zero_lengths = b"\x00" * 257
        with self.assertRaises(ValueError):
            decompress(struct.pack(">II", 1, 0) + zero_lengths)
        bad_lengths = bytearray(257)
        bad_lengths[0] = 1
        with self.assertRaises(ValueError):
            decompress(struct.pack(">II", 0, 0) + bytes(bad_lengths))
        with self.assertRaises(ValueError):
            decompress(struct.pack(">II", 0, 0) + zero_lengths + b"\x00")

        # Oversubscribed Huffman code-length tables (Kraft sum > 1)
        oversub1 = bytearray(257)
        oversub1[0] = oversub1[1] = oversub1[2] = 1
        with self.assertRaises(ValueError):
            decompress(struct.pack(">II", 0, 1) + bytes(oversub1) + b"\x00")

        oversub2 = bytearray(257)
        oversub2[0] = 1
        oversub2[1] = oversub2[2] = oversub2[3] = 2
        with self.assertRaises(ValueError):
            decompress(struct.pack(">II", 0, 1) + bytes(oversub2) + b"\x00")

        # Invalid codeword in stream (single symbol length 1 gets code 0, bit '1' is invalid)
        single = bytearray(257)
        single[2] = 1
        with self.assertRaises(ValueError):
            decompress(struct.pack(">II", 0, 1) + bytes(single) + b"\x80")

        # Unassigned codeword '11' in undersubscribed table {2: 1, 3: 2}
        under = bytearray(257)
        under[2] = 1
        under[3] = 2
        with self.assertRaises(ValueError):
            decompress(struct.pack(">II", 0, 1) + bytes(under) + b"\xc0")


if __name__ == "__main__":
    unittest.main()
