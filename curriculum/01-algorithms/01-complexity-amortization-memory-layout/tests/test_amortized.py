import random
import unittest

from amortized import DynamicArray, RingBuffer


class TestDynamicArrayConstruction(unittest.TestCase):
    def test_invalid_initial_capacity(self) -> None:
        for bad in (0, -1, -100):
            with self.assertRaises(ValueError):
                DynamicArray(bad)

    def test_initial_state(self) -> None:
        arr = DynamicArray()
        self.assertEqual(len(arr), 0)
        self.assertEqual(arr.capacity, 4)
        self.assertEqual(arr.copy_count, 0)
        self.assertEqual(arr.resize_count, 0)
        self.assertEqual(arr.amortized_cost(), 0.0)
        self.assertEqual(list(arr), [])

        custom = DynamicArray(1)
        self.assertEqual(custom.capacity, 1)
        self.assertEqual(len(custom), 0)


class TestDynamicArrayGrowth(unittest.TestCase):
    def test_capacity_sequence_from_initial_4(self) -> None:
        arr = DynamicArray(4)
        for i in range(4):
            arr.append(i)
        self.assertEqual(arr.capacity, 4)  # full, but not yet grown
        self.assertEqual(arr.copy_count, 0)
        self.assertEqual(arr.resize_count, 0)

        arr.append(4)  # 5th append doubles 4 -> 8, copying 4 elements
        self.assertEqual(arr.capacity, 8)
        self.assertEqual(arr.copy_count, 4)
        self.assertEqual(arr.resize_count, 1)

        for i in range(5, 8):
            arr.append(i)
        self.assertEqual(arr.capacity, 8)

        arr.append(8)  # 9th append doubles 8 -> 16, copying 8 elements
        self.assertEqual(arr.capacity, 16)
        self.assertEqual(arr.copy_count, 12)
        self.assertEqual(arr.resize_count, 2)
        self.assertEqual(list(arr), list(range(9)))

    def test_growth_from_capacity_1(self) -> None:
        arr = DynamicArray(1)
        arr.append("a")
        self.assertEqual(arr.capacity, 1)
        arr.append("b")
        self.assertEqual(arr.capacity, 2)
        arr.append("c")
        self.assertEqual(arr.capacity, 4)
        self.assertEqual(list(arr), ["a", "b", "c"])

    def test_none_items_are_stored(self) -> None:
        arr = DynamicArray(2)
        arr.append(None)
        arr.append(0)
        self.assertEqual(len(arr), 2)
        self.assertIsNone(arr[0])
        self.assertEqual(arr[1], 0)


class TestDynamicArrayAccess(unittest.TestCase):
    def setUp(self) -> None:
        self.arr = DynamicArray(4)
        for value in ("a", "b", "c"):
            self.arr.append(value)

    def test_getitem_positive_and_negative(self) -> None:
        self.assertEqual(self.arr[0], "a")
        self.assertEqual(self.arr[2], "c")
        self.assertEqual(self.arr[-1], "c")
        self.assertEqual(self.arr[-3], "a")

    def test_getitem_out_of_range(self) -> None:
        for bad in (3, 100, -4, -100):
            with self.assertRaises(IndexError):
                self.arr[bad]
        with self.assertRaises(IndexError):
            DynamicArray()[0]

    def test_setitem_positive_and_negative(self) -> None:
        self.arr[0] = "z"
        self.arr[-1] = "y"
        self.assertEqual(list(self.arr), ["z", "b", "y"])
        self.assertEqual(len(self.arr), 3)

    def test_setitem_out_of_range_leaves_contents_untouched(self) -> None:
        for bad in (3, -4):
            with self.assertRaises(IndexError):
                self.arr[bad] = "nope"
        self.assertEqual(list(self.arr), ["a", "b", "c"])

    def test_iter_and_len(self) -> None:
        self.assertEqual([x for x in self.arr], ["a", "b", "c"])
        self.assertEqual(list(reversed(self.arr)), ["c", "b", "a"])
        self.assertEqual(len(self.arr), 3)


class TestDynamicArrayPopAndShrink(unittest.TestCase):
    def test_pop_order_and_errors(self) -> None:
        arr = DynamicArray(4)
        with self.assertRaises(IndexError):
            arr.pop()
        for i in range(3):
            arr.append(i)
        self.assertEqual(arr.pop(), 2)
        self.assertEqual(arr.pop(), 1)
        self.assertEqual(list(arr), [0])
        self.assertEqual(arr.pop(), 0)
        self.assertEqual(len(arr), 0)
        with self.assertRaises(IndexError):
            arr.pop()

    def test_hysteresis_shrinks_only_at_quarter_full(self) -> None:
        arr = DynamicArray(4)  # initial capacity 4
        for i in range(9):
            arr.append(i)
        self.assertEqual(arr.capacity, 16)

        # Pop down to 8 items: half full must NOT shrink.
        for _ in range(1):
            arr.pop()
        self.assertEqual(len(arr), 8)
        self.assertEqual(arr.capacity, 16)

        # Pop to 5 items: still above 16 // 4, no shrink.
        for _ in range(3):
            arr.pop()
        self.assertEqual(len(arr), 5)
        self.assertEqual(arr.capacity, 16)

        # Pop to 4 items: 4 <= 16 // 4 triggers shrink 16 -> 8.
        arr.pop()
        self.assertEqual(len(arr), 4)
        self.assertEqual(arr.capacity, 8)
        self.assertEqual(list(arr), [0, 1, 2, 3])

        # 3 items is above 8 // 4 == 2: no shrink.
        arr.pop()
        self.assertEqual(len(arr), 3)
        self.assertEqual(arr.capacity, 8)

        # 2 items: 2 <= 8 // 4 triggers shrink 8 -> max(4, 4) == 4.
        arr.pop()
        self.assertEqual(len(arr), 2)
        self.assertEqual(arr.capacity, 4)
        self.assertEqual(list(arr), [0, 1])

    def test_never_shrinks_below_initial_capacity(self) -> None:
        arr = DynamicArray(4)
        for i in range(20):
            arr.append(i)
        for _ in range(20):
            arr.pop()
            self.assertGreaterEqual(arr.capacity, 4)
        self.assertEqual(arr.capacity, 4)
        self.assertEqual(len(arr), 0)
        self.assertEqual(list(arr), [])

        # A larger initial capacity, reached only by doubling, is the floor.
        other = DynamicArray(3)
        for i in range(10):
            other.append(i)
        for _ in range(10):
            other.pop()
            self.assertGreaterEqual(other.capacity, 3)
        self.assertEqual(other.capacity, 3)

    def test_hysteresis_prevents_thrashing(self) -> None:
        arr = DynamicArray(4)
        for i in range(9):
            arr.append(i)
        self.assertEqual(arr.capacity, 16)
        # Popping to 4 items (quarter full) shrinks 16 -> 8 once.
        for _ in range(5):
            arr.pop()
        self.assertEqual(len(arr), 4)
        self.assertEqual(arr.capacity, 8)
        resizes_before = arr.resize_count
        copies_before = arr.copy_count
        # Now half full: alternating pop/append (4 <-> 3) must never resize.
        # (Shrinking at half full would thrash; hysteresis prevents it.)
        for i in range(50):
            arr.pop()
            arr.append(i)
        self.assertEqual(arr.resize_count, resizes_before)
        self.assertEqual(arr.copy_count, copies_before)
        self.assertEqual(arr.capacity, 8)
        self.assertEqual(len(arr), 4)

    def test_contents_preserved_across_shrinks(self) -> None:
        arr = DynamicArray(4)
        for i in range(30):
            arr.append(i)
        for _ in range(30):
            self.assertEqual(arr.pop(), len(arr))  # value == index removed
            self.assertEqual(list(arr), list(range(len(arr))))


class TestAmortizedCost(unittest.TestCase):
    def test_copy_count_bound_after_1000_appends(self) -> None:
        arr = DynamicArray(4)
        for i in range(1000):
            arr.append(i)
        # Geometric growth: copies = 4 + 8 + ... + 512 = 1020 < 2 * 1000.
        self.assertLess(arr.copy_count, 2000)
        self.assertLess(arr.amortized_cost(), 3.0)
        self.assertGreaterEqual(arr.amortized_cost(), 1.0)
        self.assertEqual(list(arr), list(range(1000)))

    def test_amortized_cost_formula(self) -> None:
        arr = DynamicArray(4)
        for i in range(5):
            arr.append(i)
        # One grow copied 4 elements; 5 appends happened.
        self.assertEqual(arr.amortized_cost(), (4 + 5) / 5)

    def test_no_copies_without_growth(self) -> None:
        arr = DynamicArray(8)
        for i in range(3):
            arr.append(i)
        self.assertEqual(arr.copy_count, 0)
        self.assertEqual(arr.amortized_cost(), 1.0)


class TestDynamicArrayDifferential(unittest.TestCase):
    def test_random_ops_against_list(self) -> None:
        rng = random.Random(42)
        arr = DynamicArray(2)
        ref: list[int] = []
        for _ in range(2000):
            op = rng.choices(["append", "pop", "set"], weights=[0.55, 0.35, 0.10])[0]
            if op == "append" or not ref:
                value = rng.randint(0, 999)
                arr.append(value)
                ref.append(value)
            elif op == "pop":
                self.assertEqual(arr.pop(), ref.pop())
            else:
                idx = rng.randrange(len(ref))
                value = rng.randint(0, 999)
                arr[idx] = value
                ref[idx] = value
            self.assertEqual(len(arr), len(ref))
            self.assertEqual(list(arr), ref)
            if ref:
                self.assertEqual(arr[-1], ref[-1])
                self.assertGreaterEqual(arr.capacity, len(ref))
            self.assertGreaterEqual(arr.capacity, 2)


class TestRingBufferConstruction(unittest.TestCase):
    def test_invalid_capacity(self) -> None:
        for bad in (0, -1, -50):
            with self.assertRaises(ValueError):
                RingBuffer(bad)

    def test_initial_state(self) -> None:
        buf = RingBuffer(3)
        self.assertEqual(buf.capacity, 3)
        self.assertEqual(len(buf), 0)
        self.assertFalse(buf.is_full)
        self.assertEqual(list(buf), [])


class TestRingBufferBehavior(unittest.TestCase):
    def test_append_and_popleft_order(self) -> None:
        buf = RingBuffer(3)
        buf.append("a")
        buf.append("b")
        self.assertEqual(len(buf), 2)
        self.assertFalse(buf.is_full)
        self.assertEqual(buf.popleft(), "a")
        self.assertEqual(buf.popleft(), "b")
        self.assertEqual(len(buf), 0)
        with self.assertRaises(IndexError):
            buf.popleft()

    def test_popleft_empty_raises(self) -> None:
        with self.assertRaises(IndexError):
            RingBuffer(1).popleft()

    def test_overwrite_oldest_when_full(self) -> None:
        buf = RingBuffer(3)
        for i in range(3):
            buf.append(i)
        self.assertTrue(buf.is_full)
        buf.append(3)  # overwrites 0
        self.assertEqual(len(buf), 3)
        self.assertTrue(buf.is_full)
        self.assertEqual(list(buf), [1, 2, 3])
        buf.append(4)  # overwrites 1
        self.assertEqual(list(buf), [2, 3, 4])
        self.assertEqual(buf.popleft(), 2)
        self.assertEqual(list(buf), [3, 4])
        self.assertFalse(buf.is_full)

    def test_wraparound_after_many_cycles(self) -> None:
        buf = RingBuffer(4)
        for i in range(20):
            buf.append(i)
        self.assertEqual(list(buf), [16, 17, 18, 19])
        for expected in (16, 17):
            self.assertEqual(buf.popleft(), expected)
        buf.append(20)
        buf.append(21)
        self.assertEqual(list(buf), [18, 19, 20, 21])
        self.assertEqual([buf.popleft() for _ in range(4)], [18, 19, 20, 21])
        self.assertEqual(len(buf), 0)

    def test_capacity_one(self) -> None:
        buf = RingBuffer(1)
        buf.append("x")
        self.assertTrue(buf.is_full)
        buf.append("y")  # overwrites "x"
        self.assertEqual(list(buf), ["y"])
        self.assertEqual(buf[0], "y")
        self.assertEqual(buf[-1], "y")
        self.assertEqual(buf.popleft(), "y")
        with self.assertRaises(IndexError):
            buf.popleft()

    def test_getitem_absolute_and_negative(self) -> None:
        buf = RingBuffer(4)
        for i in range(6):  # buffer ends holding [2, 3, 4, 5]
            buf.append(i)
        self.assertEqual(buf[0], 2)
        self.assertEqual(buf[3], 5)
        self.assertEqual(buf[-1], 5)
        self.assertEqual(buf[-4], 2)
        for bad in (4, 10, -5, -10):
            with self.assertRaises(IndexError):
                buf[bad]
        with self.assertRaises(IndexError):
            RingBuffer(2)[0]


class TestRingBufferDifferential(unittest.TestCase):
    def test_random_ops_against_list_model(self) -> None:
        rng = random.Random(42)
        buf = RingBuffer(5)
        ref: list[int] = []
        for _ in range(2000):
            op = rng.choices(["append", "popleft"], weights=[0.6, 0.4])[0]
            if op == "append" or not ref:
                value = rng.randint(0, 999)
                buf.append(value)
                ref.append(value)
                if len(ref) > 5:
                    ref.pop(0)  # oldest overwritten
            else:
                self.assertEqual(buf.popleft(), ref.pop(0))
            self.assertEqual(len(buf), len(ref))
            self.assertEqual(list(buf), ref)
            self.assertEqual(buf.is_full, len(ref) == 5)
            self.assertEqual(buf.capacity, 5)
            if ref:
                self.assertEqual(buf[-1], ref[-1])
                self.assertEqual(buf[0], ref[0])


if __name__ == "__main__":
    unittest.main()
