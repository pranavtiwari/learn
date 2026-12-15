import random
import unittest

from hash_table import RobinHoodHashMap


class _CollidingKey:
    """Helper key that forces hash collisions into the exact same bucket."""

    def __init__(self, name: str, fixed_hash: int) -> None:
        self.name = name
        self._h = fixed_hash

    def __hash__(self) -> int:
        return self._h

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _CollidingKey) and self.name == other.name

    def __repr__(self) -> str:
        return f"Key({self.name!r}, h={self._h})"


class TestRobinHoodHashMap(unittest.TestCase):
    def test_basic_put_get_update(self) -> None:
        m = RobinHoodHashMap()
        self.assertEqual(len(m), 0)
        self.assertIsNone(m.get("missing"))
        self.assertEqual(m.get("missing", -1), -1)

        m.put("a", 1)
        m.put("b", 2)
        self.assertEqual(len(m), 2)
        self.assertEqual(m.get("a"), 1)
        self.assertEqual(m.get("b"), 2)
        self.assertIn("a", m)
        self.assertNotIn("c", m)

        # Update existing key should not change size
        m.put("a", 100)
        self.assertEqual(len(m), 2)
        self.assertEqual(m.get("a"), 100)

    def test_none_value_is_preserved(self) -> None:
        m = RobinHoodHashMap()
        m.put("null_key", None)
        self.assertIn("null_key", m)
        self.assertIsNone(m.get("null_key", "fallback"))

    def test_heavy_collisions_and_deletion(self) -> None:
        m = RobinHoodHashMap(initial_capacity=8)
        keys = [_CollidingKey(f"k{i}", 3) for i in range(12)]
        for idx, k in enumerate(keys):
            m.put(k, idx)

        self.assertEqual(len(m), 12)
        self.assertGreater(m.capacity, 8)

        # Delete middle keys and verify probe chains stay intact
        for idx in [0, 3, 5, 7, 11]:
            self.assertTrue(m.delete(keys[idx]))
            self.assertFalse(m.delete(keys[idx]))  # second delete returns False

        for idx, k in enumerate(keys):
            if idx in {0, 3, 5, 7, 11}:
                self.assertNotIn(k, m)
                self.assertIsNone(m.get(k))
            else:
                self.assertIn(k, m)
                self.assertEqual(m.get(k), idx)

    def test_wraparound_probing(self) -> None:
        # Force keys to hash to the last bucket so probing wraps around to 0
        m = RobinHoodHashMap(initial_capacity=8)
        k1 = _CollidingKey("wrap1", 7)
        k2 = _CollidingKey("wrap2", 7)
        k3 = _CollidingKey("wrap3", 7)
        m.put(k1, 1)
        m.put(k2, 2)
        m.put(k3, 3)

        self.assertTrue(m.delete(k1))
        self.assertEqual(m.get(k2), 2)
        self.assertEqual(m.get(k3), 3)

    def test_randomized_differential_against_dict(self) -> None:
        rng = random.Random(42)
        m = RobinHoodHashMap(initial_capacity=4)
        ref: dict[int, int] = {}

        for step in range(3000):
            op = rng.choices(["put", "get", "delete"], weights=[0.5, 0.25, 0.25])[0]
            k = rng.randint(0, 250)
            if op == "put":
                m.put(k, step)
                ref[k] = step
            elif op == "get":
                self.assertEqual(m.get(k), ref.get(k))
                self.assertEqual(k in m, k in ref)
            else:
                self.assertEqual(m.delete(k), ref.pop(k, None) is not None)
            self.assertEqual(len(m), len(ref))

        self.assertEqual(set(m.keys()), set(ref.keys()))


if __name__ == "__main__":
    unittest.main()
