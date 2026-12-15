import random
import unittest
from dataclasses import FrozenInstanceError

from proptest import (
    FuzzResult,
    PropertyResult,
    check_property,
    fuzz_bytes,
    int_candidates,
    mutate_bytes,
    shrink_towards_zero,
)


def _int_0_20(rng: random.Random) -> int:
    return rng.randint(0, 20)


class TestCheckProperty(unittest.TestCase):
    def test_failing_property_is_found_and_reproducible(self) -> None:
        result = check_property(_int_0_20, lambda x: x < 5, trials=100, seed=0)
        self.assertFalse(result.passed)
        self.assertIsNotNone(result.counterexample)
        self.assertGreaterEqual(result.counterexample, 5)
        self.assertLessEqual(result.counterexample, 20)
        self.assertLessEqual(result.trials_run, 100)
        self.assertGreaterEqual(result.trials_run, 1)
        self.assertEqual(result.seed, 0)

        again = check_property(_int_0_20, lambda x: x < 5, trials=100, seed=0)
        self.assertEqual(result, again)

    def test_passing_property_runs_all_trials(self) -> None:
        result = check_property(_int_0_20, lambda x: x >= 0, trials=50, seed=1)
        self.assertEqual(result, PropertyResult(True, None, 50, 1))

    def test_raising_predicate_records_counterexample(self) -> None:
        def predicate(x: int) -> bool:
            if x >= 10:
                raise ValueError("boom")
            return True

        result = check_property(_int_0_20, predicate, trials=100, seed=0)
        self.assertFalse(result.passed)
        self.assertIsNotNone(result.counterexample)
        self.assertGreaterEqual(result.counterexample, 10)

    def test_falsy_predicate_counts_as_failure(self) -> None:
        result = check_property(lambda rng: 7, lambda x: None, trials=10, seed=3)
        self.assertFalse(result.passed)
        self.assertEqual(result.counterexample, 7)
        self.assertEqual(result.trials_run, 1)

    def test_zero_trials_passes_vacuously(self) -> None:
        result = check_property(_int_0_20, lambda x: False, trials=0, seed=9)
        self.assertEqual(result, PropertyResult(True, None, 0, 9))

    def test_greedy_shrink_with_int_candidates(self) -> None:
        result = check_property(
            _int_0_20, lambda x: x < 5, trials=100, seed=0, shrink=int_candidates
        )
        self.assertFalse(result.passed)
        self.assertEqual(result.counterexample, 5)
        self.assertLessEqual(result.trials_run, 100)

    def test_shrink_not_invoked_when_property_passes(self) -> None:
        calls: list = []

        def shrink(value: int) -> list:
            calls.append(value)
            return int_candidates(value)

        result = check_property(
            _int_0_20, lambda x: x >= 0, trials=20, seed=2, shrink=shrink
        )
        self.assertTrue(result.passed)
        self.assertEqual(calls, [])

    def test_result_is_frozen(self) -> None:
        result = PropertyResult(True, None, 1, 0)
        with self.assertRaises(FrozenInstanceError):
            result.passed = False  # type: ignore[misc]


class TestShrinking(unittest.TestCase):
    def test_int_candidates_values(self) -> None:
        self.assertEqual(list(int_candidates(10)), [0, 5, 9])
        self.assertEqual(list(int_candidates(2)), [0, 1])
        self.assertEqual(list(int_candidates(1)), [0])

    def test_int_candidates_non_positive(self) -> None:
        self.assertEqual(list(int_candidates(0)), [])
        self.assertEqual(list(int_candidates(-3)), [])

    def test_shrink_towards_zero_binary_search(self) -> None:
        self.assertEqual(shrink_towards_zero(37, lambda x: x < 5), 5)
        self.assertEqual(shrink_towards_zero(20, lambda x: x < 1), 1)
        self.assertEqual(shrink_towards_zero(5, lambda x: x < 5), 5)

    def test_shrink_towards_zero_zero_case(self) -> None:
        self.assertEqual(shrink_towards_zero(37, lambda x: x < 0), 0)
        self.assertEqual(shrink_towards_zero(37, lambda x: False), 0)
        self.assertEqual(shrink_towards_zero(0, lambda x: False), 0)

    def test_shrink_towards_zero_exceptions_count_as_failure(self) -> None:
        def predicate(x: int) -> bool:
            if x >= 3:
                raise ValueError("too big")
            return True

        self.assertEqual(shrink_towards_zero(40, predicate), 3)


class TestMutateBytes(unittest.TestCase):
    def test_never_crashes_and_length_sane(self) -> None:
        for seed in range(200):
            for data in (b"", b"a", b"hello", bytes(range(32))):
                out = mutate_bytes(data, random.Random(seed))
                self.assertIsInstance(out, bytes)
                self.assertGreaterEqual(len(out), 1)
                self.assertLessEqual(len(out), len(data) + 3)

    def test_empty_input_gives_single_byte(self) -> None:
        for seed in range(50):
            out = mutate_bytes(b"", random.Random(seed))
            self.assertEqual(len(out), 1)

    def test_deterministic_per_seed(self) -> None:
        a = mutate_bytes(b"hello world", random.Random(42))
        b = mutate_bytes(b"hello world", random.Random(42))
        self.assertEqual(a, b)

    def test_mutations_vary_output(self) -> None:
        outputs = {mutate_bytes(b"hello", random.Random(s)) for s in range(200)}
        self.assertGreater(len(outputs), 20)


class TestFuzzBytes(unittest.TestCase):
    def test_finds_planted_bug_in_corpus(self) -> None:
        def target(data: bytes) -> bool:
            if b"BUG" in data:
                raise ValueError("planted bug")
            return True

        result = fuzz_bytes(target, seed=0, iterations=10, corpus=[b"BUG"])
        self.assertFalse(result.passed)
        self.assertEqual(result.failing_input, b"BUG")
        self.assertEqual(result.iterations_run, 1)
        self.assertEqual(result.seed, 0)

        again = fuzz_bytes(target, seed=0, iterations=10, corpus=[b"BUG"])
        self.assertEqual(result, again)

    def test_returning_false_counts_as_failure(self) -> None:
        result = fuzz_bytes(
            lambda d: d != b"bad",
            seed=7,
            iterations=10,
            corpus=[b"ok", b"bad"],
        )
        self.assertFalse(result.passed)
        self.assertEqual(result.failing_input, b"bad")
        self.assertEqual(result.iterations_run, 2)

    def test_harmless_target_passes_all_iterations(self) -> None:
        result = fuzz_bytes(lambda d: True, seed=3, iterations=50, corpus=[b"seed"])
        self.assertEqual(result, FuzzResult(True, None, 50, 3))

    def test_no_corpus_still_runs_and_is_deterministic(self) -> None:
        seen1: list = []
        seen2: list = []

        def t1(data: bytes) -> bool:
            seen1.append(data)
            return True

        def t2(data: bytes) -> bool:
            seen2.append(data)
            return True

        r1 = fuzz_bytes(t1, seed=11, iterations=30)
        r2 = fuzz_bytes(t2, seed=11, iterations=30)
        self.assertEqual(r1, r2)
        self.assertEqual(seen1, seen2)
        self.assertTrue(all(isinstance(d, bytes) and d for d in seen1))

    def test_result_is_frozen(self) -> None:
        result = FuzzResult(False, b"x", 1, 0)
        with self.assertRaises(FrozenInstanceError):
            result.passed = True  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main()
