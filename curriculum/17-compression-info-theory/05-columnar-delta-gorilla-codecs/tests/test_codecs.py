import math
import random
import struct
import unittest

from columnar_codecs import (
    decode_int_column,
    decode_svarint,
    decode_uvarint,
    delta_decode,
    delta_delta_decode,
    delta_delta_encode,
    delta_encode,
    encode_int_column,
    encode_svarint,
    encode_uvarint,
    frame_of_reference_decode,
    frame_of_reference_encode,
    gorilla_decode,
    gorilla_encode,
)


def _bits(values):
    return [struct.unpack(">Q", struct.pack(">d", v))[0] for v in values]


class TestVarint(unittest.TestCase):
    def test_known_bytes(self):
        self.assertEqual(encode_uvarint(0), b"\x00")
        self.assertEqual(encode_uvarint(127), b"\x7f")
        self.assertEqual(encode_uvarint(128), b"\x80\x01")
        self.assertEqual(encode_uvarint(300), b"\xac\x02")
        self.assertEqual(decode_uvarint(b"\xac\x02"), (300, 2))

    def test_roundtrips_and_offsets(self):
        for v in [0, 1, 63, 64, 127, 128, 16383, 16384, 2**32, 2**64 - 1]:
            blob = encode_uvarint(v)
            self.assertEqual(decode_uvarint(blob), (v, len(blob)))
        blob = b"\xff" + encode_uvarint(12345) + encode_uvarint(7)
        value, pos = decode_uvarint(blob, 1)
        self.assertEqual(value, 12345)
        self.assertEqual(decode_uvarint(blob, pos)[0], 7)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            encode_uvarint(-1)
        with self.assertRaises(ValueError):
            encode_uvarint(2**64)
        with self.assertRaises(ValueError):
            decode_uvarint(b"\x80")
        with self.assertRaises(ValueError):
            decode_uvarint(b"\x80" * 11)
        with self.assertRaises(ValueError):
            decode_uvarint(b"\x80" * 9 + b"\x7f")
        with self.assertRaises(ValueError):
            decode_uvarint(b"\x80" * 9 + b"\x02")
        with self.assertRaises(ValueError):
            decode_uvarint(b"\x01", offset=5)
        with self.assertRaises(ValueError):
            decode_uvarint(b"")


class TestSvarint(unittest.TestCase):
    def test_zigzag_mapping(self):
        cases = {0: b"\x00", -1: b"\x01", 1: b"\x02", -2: b"\x03", 2: b"\x04"}
        for value, blob in cases.items():
            self.assertEqual(encode_svarint(value), blob)
            self.assertEqual(decode_svarint(blob)[0], value)

    def test_roundtrips(self):
        for v in [-(2**63), 2**63 - 1, -123456, 987654321]:
            blob = encode_svarint(v)
            self.assertEqual(decode_svarint(blob), (v, len(blob)))

    def test_out_of_range(self):
        with self.assertRaises(ValueError):
            encode_svarint(2**63)
        with self.assertRaises(ValueError):
            encode_svarint(-(2**63) - 1)


class TestDeltas(unittest.TestCase):
    def test_delta(self):
        self.assertEqual(delta_encode([]), [])
        self.assertEqual(delta_encode([5]), [5])
        self.assertEqual(delta_encode([10, 15, 13, 30]), [10, 5, -2, 17])
        for vals in [[], [1], [3, 1, 4, 1, 5, 9], list(range(50))]:
            self.assertEqual(delta_decode(delta_encode(vals)), vals)

    def test_delta_delta(self):
        self.assertEqual(delta_delta_encode([]), [])
        self.assertEqual(delta_delta_encode([7]), [7])
        self.assertEqual(delta_delta_encode([100, 160, 220]), [100, 60, 0])
        stamps = [1_700_000_000 + 60 * i for i in range(100)]
        self.assertEqual(delta_delta_encode(stamps)[2:], [0] * 98)
        for vals in [[], [1], [2, 5], [10, 9, 20, 0, -5]]:
            self.assertEqual(delta_delta_decode(delta_delta_encode(vals)), vals)


class TestFor(unittest.TestCase):
    def test_roundtrips(self):
        rng = random.Random(6)
        samples = [
            [],
            [42],
            [7] * 100,
            [-5, 0, 5, -100, 100],
            [rng.randrange(1000, 1010) for _ in range(500)],
            [rng.randrange(-10**6, 10**6) for _ in range(200)],
        ]
        for vals in samples:
            with self.subTest(n=len(vals)):
                self.assertEqual(
                    frame_of_reference_decode(frame_of_reference_encode(vals)), vals
                )

    def test_small_range_is_compact(self):
        vals = [1000 + (i % 8) for i in range(800)]
        blob = frame_of_reference_encode(vals)
        self.assertLess(len(blob), 500)  # 3 bits/value + tiny header

    def test_truncated(self):
        blob = frame_of_reference_encode([1, 2, 3, 1000])
        with self.assertRaises(ValueError):
            frame_of_reference_decode(blob[:-1])
        with self.assertRaises(ValueError):
            frame_of_reference_decode(b"")
        with self.assertRaises(ValueError):
            frame_of_reference_decode(b"\x01\x00")
        # Width > 64 is rejected.
        with self.assertRaises(ValueError):
            frame_of_reference_decode(b"\x01\x00\x41" + b"\x00" * 9)

    def test_full_64bit_width_and_overflow(self):
        extreme = [-(2**63), 2**63 - 1, 0, -(2**63) + 5]
        self.assertEqual(
            frame_of_reference_decode(frame_of_reference_encode(extreme)), extreme
        )
        with self.assertRaises(ValueError):
            frame_of_reference_encode([-(2**63), 2**63])


class TestGorilla(unittest.TestCase):
    def _roundtrip(self, values):
        decoded = gorilla_decode(gorilla_encode(values))
        self.assertEqual(_bits(decoded), _bits(values))

    def test_roundtrips(self):
        rng = random.Random(8)
        self._roundtrip([])
        self._roundtrip([3.14])
        self._roundtrip([1.0] * 50)
        self._roundtrip([float(i) for i in range(100)])
        self._roundtrip([-0.5, 0.0, 1234.5678, -98765.4321])
        self._roundtrip([rng.uniform(-1e6, 1e6) for _ in range(100)])
        self._roundtrip([math.sin(i / 10.0) for i in range(200)])

    def test_ieee754_edge_cases_and_window_clamps(self):
        # Exercises -0.0, +/-inf, NaN, lead > 31 clamp (nextafter), and meaningful == 64 (-5e-324).
        specials = [
            0.0,
            -0.0,
            1.0,
            math.nextafter(1.0, 2.0),  # lead == 63 -> clamps to 31
            0.0,
            -5e-324,                   # sign flip -> lead == 0, trail == 0 (meaningful == 64)
            math.inf,
            -math.inf,
            math.nan,
            math.nan,
        ]
        self._roundtrip(specials)

    def test_smooth_series_compresses(self):
        # A ramp with half-unit steps: consecutive IEEE-754 patterns share
        # long leading/trailing zero runs in their XOR.
        values = [1000.0 + i * 0.5 for i in range(500)]
        blob = gorilla_encode(values)
        self.assertLess(len(blob), 8 * len(values) * 0.6)

    def test_truncated_and_empty(self):
        with self.assertRaises(ValueError):
            gorilla_decode(b"")
        blob = gorilla_encode([1.0, 2.0, 3.0])
        with self.assertRaises(ValueError):
            gorilla_decode(blob[:-1])
        # Corrupt control=10 (reuse prior window) on second sample with no prior window:
        # count=2 (0x02), first float64 (0x00*8), then bit 1, bit 0 -> 0b10000000 = 0x80
        with self.assertRaises(ValueError):
            gorilla_decode(b"\x02" + b"\x00" * 8 + b"\x80")
        # Corrupt meaningful > 64 - lead: count=2, first float64, ctrl 11 + lead=10 (01010) + meaningful-1=63 (111111) -> meaningful=64 > 54
        bad_bits = (0b11_01010_111111_000 << (16 - 13)) & 0xFFFF
        with self.assertRaises(ValueError):
            gorilla_decode(b"\x02" + b"\x00" * 8 + bad_bits.to_bytes(2, "big"))


class TestIntColumn(unittest.TestCase):
    def test_roundtrips(self):
        stamps = [1_700_000_000 + 60 * i + (i % 3) for i in range(500)]
        for vals in [[], [9], stamps, [5, -5, 500, -500] * 25]:
            self.assertEqual(decode_int_column(encode_int_column(vals)), vals)

    def test_timestamps_compact(self):
        stamps = [1_700_000_000 + 60 * i for i in range(1000)]
        blob = encode_int_column(stamps)
        self.assertLess(len(blob), 2 * len(stamps))

    def test_corrupt_int_column(self):
        with self.assertRaises(ValueError):
            decode_int_column(b"")
        blob = encode_int_column([10, 20, 30, 40])
        with self.assertRaises(ValueError):
            decode_int_column(blob[:-1])


if __name__ == "__main__":
    unittest.main()
