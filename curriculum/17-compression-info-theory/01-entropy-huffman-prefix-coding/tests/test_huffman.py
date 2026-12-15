import random
import struct
import unittest
from collections import Counter

from huffman import (
    BitReader,
    BitWriter,
    build_code_lengths,
    canonical_codes,
    compress,
    decompress,
    kraft_sum,
    shannon_entropy_bits,
    symbol_frequencies,
)


def _is_prefix(short: tuple[int, int], long: tuple[int, int]) -> bool:
    code_s, len_s = short
    code_l, len_l = long
    if len_s > len_l:
        return False
    return (code_l >> (len_l - len_s)) == code_s


class TestEntropyAndFrequencies(unittest.TestCase):
    def test_frequencies(self) -> None:
        self.assertEqual(symbol_frequencies(b""), Counter())
        self.assertEqual(symbol_frequencies(b"aab"), Counter({97: 2, 98: 1}))
        self.assertEqual(symbol_frequencies(bytes([0, 255, 0])), Counter({0: 2, 255: 1}))

    def test_entropy_empty_and_constant(self) -> None:
        self.assertEqual(shannon_entropy_bits(b""), 0.0)
        self.assertEqual(shannon_entropy_bits(b"aaaaa"), 0.0)
        self.assertEqual(shannon_entropy_bits(bytes([7]) * 100), 0.0)

    def test_entropy_two_equiprobable(self) -> None:
        self.assertEqual(shannon_entropy_bits(b"\x00\xff" * 50), 1.0)

    def test_entropy_four_equiprobable(self) -> None:
        self.assertEqual(shannon_entropy_bits(b"abcd" * 25), 2.0)
        self.assertEqual(shannon_entropy_bits(bytes(range(256))), 8.0)

    def test_entropy_skewed_approx(self) -> None:
        # p(a)=3/4, p(b)=1/4 -> H = -(0.75*log2(0.75) + 0.25*log2(0.25)) ~= 0.811278
        self.assertAlmostEqual(shannon_entropy_bits(b"aaab"), 0.8112781244591328, places=9)


class TestKraftSum(unittest.TestCase):
    def test_kraft_sum_values(self) -> None:
        self.assertEqual(kraft_sum({}), 0.0)
        self.assertEqual(kraft_sum({97: 1}), 0.5)
        self.assertEqual(kraft_sum({97: 1, 98: 2, 99: 2}), 1.0)
        self.assertEqual(kraft_sum({97: 2, 98: 2, 99: 2, 100: 2}), 1.0)
        self.assertEqual(kraft_sum({97: 3, 98: 3}), 0.25)


class TestBuildCodeLengths(unittest.TestCase):
    def test_empty_and_single(self) -> None:
        self.assertEqual(build_code_lengths({}), {})
        self.assertEqual(build_code_lengths({42: 7}), {42: 1})

    def test_aabbbcccc_lengths(self) -> None:
        freqs = symbol_frequencies(b"aabbbcccc")  # a=2, b=3, c=5
        lengths = build_code_lengths(freqs)
        self.assertEqual(lengths, {ord("c"): 1, ord("a"): 2, ord("b"): 2})
        self.assertEqual(sorted(lengths.values()), [1, 2, 2])

    def test_two_symbols(self) -> None:
        self.assertEqual(build_code_lengths({0: 1, 1: 100}), {0: 1, 1: 1})

    def test_complete_tree_kraft_is_one(self) -> None:
        rng = random.Random(42)
        for _ in range(25):
            n = rng.randint(2, 40)
            freqs = {sym: rng.randint(1, 1000) for sym in rng.sample(range(256), n)}
            lengths = build_code_lengths(freqs)
            self.assertEqual(set(lengths), set(freqs))
            self.assertTrue(all(l >= 1 for l in lengths.values()))
            self.assertAlmostEqual(kraft_sum(lengths), 1.0)

    def test_deterministic(self) -> None:
        freqs = {3: 5, 1: 5, 2: 5, 4: 5, 5: 1}
        self.assertEqual(build_code_lengths(freqs), build_code_lengths(dict(freqs)))


class TestCanonicalCodes(unittest.TestCase):
    def test_canonical_assignment(self) -> None:
        # lengths c=1, a=2, b=2 -> c:0, a:10, b:11
        codes = canonical_codes({97: 2, 98: 2, 99: 1})
        self.assertEqual(codes, {99: (0, 1), 97: (0b10, 2), 98: (0b11, 2)})

    def test_canonical_shift_on_length_increase(self) -> None:
        # lengths 1,2,3,3 -> 0, 10, 110, 111
        codes = canonical_codes({10: 3, 11: 1, 12: 2, 13: 3})
        self.assertEqual(
            codes,
            {11: (0b0, 1), 12: (0b10, 2), 10: (0b110, 3), 13: (0b111, 3)},
        )

    def test_empty(self) -> None:
        self.assertEqual(canonical_codes({}), {})

    def test_prefix_free_on_random_freqs(self) -> None:
        rng = random.Random(1234)
        for _ in range(25):
            n = rng.randint(2, 40)
            freqs = {sym: rng.randint(1, 500) for sym in rng.sample(range(256), n)}
            codes = canonical_codes(build_code_lengths(freqs))
            items = list(codes.values())
            for i in range(len(items)):
                for j in range(len(items)):
                    if i != j:
                        self.assertFalse(
                            _is_prefix(items[i], items[j]),
                            f"{items[i]} is a prefix of {items[j]} in {codes}",
                        )
            # every code fits its length
            for code, length in items:
                self.assertLess(code, 1 << length)


class TestBitStreams(unittest.TestCase):
    def test_roundtrip_cross_byte(self) -> None:
        writer = BitWriter()
        fields = [(0b1, 1), (0b101, 3), (0xFF, 8), (0, 4), (0x123, 12), (0, 0), (7, 3)]
        for value, count in fields:
            writer.write_bits(value, count)
        total_bits = sum(c for _, c in fields)
        self.assertEqual(writer.bit_length, total_bits)
        blob = writer.to_bytes()
        self.assertEqual(len(blob), (total_bits + 7) // 8)

        reader = BitReader(blob)
        self.assertEqual(reader.bits_remaining, len(blob) * 8)
        got = []
        for value, count in fields:
            got.append((reader.read_bits(count), count))
            if count:
                self.assertEqual(got[-1][0], value)
        self.assertEqual(reader.bits_consumed, total_bits)
        self.assertEqual(reader.tell(), total_bits)
        self.assertEqual(reader.bits_remaining, len(blob) * 8 - total_bits)

    def test_msb_first_packing(self) -> None:
        writer = BitWriter()
        writer.write_bits(0b101, 3)
        writer.write_bits(0b11, 2)
        # 10111 followed by zero padding on the right -> 0b10111000
        self.assertEqual(writer.to_bytes(), bytes([0b10111000]))
        reader = BitReader(bytes([0b10111000]))
        self.assertEqual(reader.read_bits(3), 0b101)
        self.assertEqual(reader.read_bits(2), 0b11)

    def test_to_bytes_zero_pad_and_non_mutating(self) -> None:
        writer = BitWriter()
        writer.write_bits(1, 1)
        self.assertEqual(writer.to_bytes(), b"\x80")
        self.assertEqual(writer.bit_length, 1)
        writer.write_bits(0b1111111, 7)
        self.assertEqual(writer.to_bytes(), b"\xff")
        self.assertEqual(BitWriter().to_bytes(), b"")

    def test_writer_validation(self) -> None:
        writer = BitWriter()
        with self.assertRaises(ValueError):
            writer.write_bits(8, 3)  # 8 needs 4 bits
        with self.assertRaises(ValueError):
            writer.write_bits(-1, 4)
        with self.assertRaises(ValueError):
            writer.write_bits(1, -1)
        with self.assertRaises(ValueError):
            writer.write_bits(1, 0)  # only value 0 fits in 0 bits
        writer.write_bits(0, 0)  # legal no-op
        self.assertEqual(writer.bit_length, 0)

    def test_reader_eof(self) -> None:
        reader = BitReader(b"\xff")
        self.assertEqual(reader.read_bits(8), 0xFF)
        with self.assertRaises(EOFError):
            reader.read_bits(1)
        # failed read must not consume
        self.assertEqual(reader.bits_consumed, 8)
        with self.assertRaises(ValueError):
            reader.read_bits(-1)
        empty = BitReader(b"")
        self.assertEqual(empty.bits_remaining, 0)
        with self.assertRaises(EOFError):
            empty.read_bits(1)
        self.assertEqual(empty.read_bits(0), 0)


class TestCompressDecompress(unittest.TestCase):
    def assert_roundtrip(self, data: bytes) -> bytes:
        blob = compress(data)
        self.assertEqual(decompress(blob), data)
        return blob

    def test_header_layout(self) -> None:
        blob = compress(b"aabbbcccc")
        original_length, alphabet_size = struct.unpack(">IH", blob[:6])
        self.assertEqual(original_length, 9)
        self.assertEqual(alphabet_size, 3)
        entries = blob[6:12]
        self.assertEqual(
            entries,
            bytes([97, 2, 98, 2, 99, 1]),  # ascending symbols, lengths {c:1,a:2,b:2}
        )

    def test_empty(self) -> None:
        blob = self.assert_roundtrip(b"")
        self.assertEqual(blob, struct.pack(">IH", 0, 0))

    def test_single_byte_repeated(self) -> None:
        self.assert_roundtrip(b"x")
        self.assert_roundtrip(b"\x00" * 1000)

    def test_all_256_bytes(self) -> None:
        self.assert_roundtrip(bytes(range(256)))
        self.assert_roundtrip(bytes(range(256)) * 4)

    def test_seeded_random(self) -> None:
        rng = random.Random(42)
        data = bytes(rng.randrange(256) for _ in range(5000))
        self.assert_roundtrip(data)

    def test_skewed_text_smaller_and_roundtrips(self) -> None:
        data = b"ab" * 1000 + b"z" * 10
        blob = self.assert_roundtrip(data)
        self.assertLess(len(blob), len(data))

    def test_entropy_band_for_symbol_bits(self) -> None:
        data = b"ab" * 1000 + b"z" * 10
        entropy = shannon_entropy_bits(data)
        freqs = symbol_frequencies(data)
        lengths = build_code_lengths(freqs)
        total_symbol_bits = sum(lengths[sym] * freq for sym, freq in freqs.items())
        self.assertGreaterEqual(total_symbol_bits, len(data) * entropy)
        self.assertLess(total_symbol_bits, len(data) * (entropy + 1))

    def test_truncated_blob_raises_value_error(self) -> None:
        blob = compress(b"hello hello hello, huffman world!" * 5)
        with self.assertRaises(ValueError):
            decompress(b"")
        with self.assertRaises(ValueError):
            decompress(blob[:3])  # truncated fixed header
        with self.assertRaises(ValueError):
            decompress(blob[:8])  # truncated code-length entries
        with self.assertRaises(ValueError):
            decompress(blob[:-1])  # truncated bitstream

    def test_truncated_header_declared_entries(self) -> None:
        # header claims 3 alphabet entries but none follow
        blob = struct.pack(">IH", 10, 3)
        with self.assertRaises(ValueError):
            decompress(blob)


if __name__ == "__main__":
    unittest.main()
