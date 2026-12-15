import json
import unittest
from contextvars import copy_context
from datetime import datetime

import safelog
from safelog import (
    StructuredLogger,
    _json_safe,
    correlation_scope,
    find_first_bad,
    format_record,
    get_correlation_id,
    minimal_reproducer,
    new_correlation_id,
    set_correlation_id,
)


def _helper_reads_correlation() -> str | None:
    """Plain function with no correlation argument: must see the scope."""
    return get_correlation_id()


class TestCorrelationId(unittest.TestCase):
    def setUp(self) -> None:
        safelog._correlation_id.set(None)

    def tearDown(self) -> None:
        safelog._correlation_id.set(None)

    def test_default_is_none_and_set_returns_token_reset(self) -> None:
        self.assertIsNone(get_correlation_id())
        token = set_correlation_id("abc-123")
        try:
            self.assertEqual(get_correlation_id(), "abc-123")
        finally:
            safelog._correlation_id.reset(token)
        self.assertIsNone(get_correlation_id())

    def test_new_correlation_id_is_unique_hex(self) -> None:
        a = new_correlation_id()
        b = new_correlation_id()
        self.assertIsInstance(a, str)
        self.assertEqual(len(a), 32)
        int(a, 16)  # uuid4 hex parses as hex
        self.assertNotEqual(a, b)

    def test_scope_propagates_to_plain_function_and_restores_none(self) -> None:
        self.assertIsNone(get_correlation_id())
        with correlation_scope("req-1"):
            self.assertEqual(get_correlation_id(), "req-1")
            self.assertEqual(_helper_reads_correlation(), "req-1")
        self.assertIsNone(get_correlation_id())

    def test_nested_scopes_restore_outer(self) -> None:
        with correlation_scope("outer"):
            self.assertEqual(get_correlation_id(), "outer")
            with correlation_scope("inner"):
                self.assertEqual(get_correlation_id(), "inner")
            self.assertEqual(get_correlation_id(), "outer")
        self.assertIsNone(get_correlation_id())

    def test_scope_restores_on_exception(self) -> None:
        with correlation_scope("outer"):
            with self.assertRaises(RuntimeError):
                with correlation_scope("inner"):
                    raise RuntimeError("boom")
            self.assertEqual(get_correlation_id(), "outer")
        self.assertIsNone(get_correlation_id())

    def test_sequential_scopes_are_isolated(self) -> None:
        with correlation_scope("first"):
            self.assertEqual(get_correlation_id(), "first")
        with correlation_scope("second"):
            self.assertEqual(get_correlation_id(), "second")
        self.assertIsNone(get_correlation_id())

    def test_copy_context_isolates_changes(self) -> None:
        def inside() -> str | None:
            set_correlation_id("ctx-only")
            return get_correlation_id()

        ctx = copy_context()
        self.assertEqual(ctx.run(inside), "ctx-only")
        self.assertIsNone(get_correlation_id())


class TestStructuredLogger(unittest.TestCase):
    def setUp(self) -> None:
        safelog._correlation_id.set(None)
        self.records: list[dict] = []
        self.logger = StructuredLogger(self.records.append)

    def tearDown(self) -> None:
        safelog._correlation_id.set(None)

    def test_record_shape_and_all_levels(self) -> None:
        self.logger.debug("dbg", n=1)
        self.logger.info("started", user="ada")
        self.logger.warning("slow", ms=42)
        self.logger.error("failed", reason="timeout")

        self.assertEqual(
            [r["level"] for r in self.records],
            ["DEBUG", "INFO", "WARNING", "ERROR"],
        )
        self.assertEqual(
            [r["event"] for r in self.records],
            ["dbg", "started", "slow", "failed"],
        )
        for record in self.records:
            self.assertIn("timestamp", record)
            self.assertIn("correlation_id", record)
            self.assertIsNone(record["correlation_id"])
            # Timestamp is a parseable, timezone-aware ISO-8601 string.
            parsed = datetime.fromisoformat(record["timestamp"])
            self.assertIsNotNone(parsed.tzinfo)
        self.assertEqual(self.records[1]["user"], "ada")
        self.assertEqual(self.records[2]["ms"], 42)

    def test_correlation_id_recorded_from_scope(self) -> None:
        with correlation_scope("req-42"):
            self.logger.info("handled")

            def inner() -> None:
                self.logger.info("inner")

            inner()
        self.assertEqual(self.records[0]["correlation_id"], "req-42")
        self.assertEqual(self.records[1]["correlation_id"], "req-42")

    def test_sink_receives_a_copy(self) -> None:
        self.logger.info("one")
        self.logger.info("two")
        self.assertIsNot(self.records[0], self.records[1])
        self.records[0]["level"] = "MUTATED"
        self.assertEqual(self.records[1]["level"], "INFO")

    def test_empty_or_non_string_event_rejected(self) -> None:
        for bad_event in ("", None, 123):
            with self.assertRaises(ValueError):
                self.logger.info(bad_event)  # type: ignore[arg-type]
        self.assertEqual(self.records, [])

    def test_reserved_fields_rejected(self) -> None:
        for key in ("timestamp", "level", "event", "correlation_id"):
            with self.assertRaises(ValueError):
                self.logger.info("ok", **{key: "shadow"})
        self.assertEqual(self.records, [])
        # ...while `event` passed by keyword alone is the event itself.
        self.logger.info(event="by_keyword")
        self.assertEqual(self.records[0]["event"], "by_keyword")

    def test_format_record_round_trips_non_serializable_fields(self) -> None:
        self.logger.info(
            "weird",
            obj=object(),
            tags={"a", "b"},
            payload=b"raw\xffbytes",
            exc=ValueError("bad input"),
            pair=(1, 2),
            nested={1: {"x": (3, 4)}},
        )
        line = format_record(self.records[0])
        parsed = json.loads(line)  # must not raise
        self.assertEqual(parsed["event"], "weird")
        self.assertEqual(sorted(parsed["tags"]), ["a", "b"])
        self.assertIsInstance(parsed["payload"], str)
        self.assertEqual(parsed["exc"], "ValueError: bad input")
        self.assertEqual(parsed["pair"], [1, 2])
        self.assertEqual(parsed["nested"], {"1": {"x": [3, 4]}})
        self.assertIsInstance(parsed["obj"], str)

    def test_format_record_on_raw_unconverted_record(self) -> None:
        raw = {
            "event": "raw",
            "obj": object(),
            "tags": {1, 2},
            "payload": b"bytes",
            "exc": RuntimeError("kaput"),
        }
        parsed = json.loads(format_record(raw))  # must not raise
        self.assertEqual(parsed["event"], "raw")
        self.assertEqual(parsed["exc"], "kaput")
        for key in ("obj", "tags", "payload"):
            self.assertIsInstance(parsed[key], str)


class TestJsonSafe(unittest.TestCase):
    def test_primitives_pass_through(self) -> None:
        for value in (None, True, 7, 2.5, "text"):
            self.assertEqual(_json_safe(value), value)

    def test_dict_keys_become_strings_recursively(self) -> None:
        self.assertEqual(
            _json_safe({1: (2, 3), "k": [4, {5: 6}]}),
            {"1": [2, 3], "k": [4, {"5": 6}]},
        )

    def test_set_tuple_and_unknown_become_json_safe(self) -> None:
        self.assertEqual(sorted(_json_safe({3, 1, 2})), [1, 2, 3])
        self.assertEqual(_json_safe((1, (2, 3))), [1, [2, 3]])
        self.assertEqual(_json_safe(b"hi"), repr(b"hi"))
        self.assertEqual(
            _json_safe(ValueError("nope")), "ValueError: nope"
        )
        obj = object()
        self.assertEqual(_json_safe(obj), repr(obj))


class TestFindFirstBad(unittest.TestCase):
    def test_exact_index_none_and_all_bad(self) -> None:
        items = list(range(10))
        self.assertEqual(
            find_first_bad(items, lambda x: x >= 4), 4
        )
        self.assertIsNone(find_first_bad(items, lambda x: False))
        self.assertEqual(find_first_bad(items, lambda x: True), 0)
        self.assertIsNone(find_first_bad([], lambda x: True))
        self.assertEqual(find_first_bad([5], lambda x: x == 5), 0)
        self.assertIsNone(find_first_bad([5], lambda x: x == 6))
        self.assertEqual(
            find_first_bad(items, lambda x: x >= 9), 9
        )

    def test_logarithmic_call_count_on_1000_items(self) -> None:
        items = list(range(1000))
        calls = {"n": 0}

        def is_bad(x: int) -> bool:
            calls["n"] += 1
            return x >= 777

        self.assertEqual(find_first_bad(items, is_bad), 777)
        self.assertLessEqual(calls["n"], 11)

    def test_predicate_exceptions_propagate(self) -> None:
        def boom(_x: int) -> bool:
            raise RuntimeError("predicate failed")

        with self.assertRaises(RuntimeError):
            find_first_bad([1, 2, 3], boom)


class TestMinimalReproducer(unittest.TestCase):
    def test_planted_pair_among_noise(self) -> None:
        def fails(xs: list) -> bool:
            return 3 in xs and 7 in xs

        items = [1, 2, 3, 4, 5, 7, 8, 9]
        result = minimal_reproducer(items, fails)
        self.assertEqual(result, [3, 7])  # minimal, order preserved
        self.assertEqual(items, [1, 2, 3, 4, 5, 7, 8, 9])  # input intact

    def test_single_culprit(self) -> None:
        result = minimal_reproducer(
            ["a", "b", "boom", "c"], lambda xs: "boom" in xs
        )
        self.assertEqual(result, ["boom"])

    def test_non_failing_input_returned_unchanged(self) -> None:
        items = [1, 2, 3]
        result = minimal_reproducer(items, lambda xs: 99 in xs)
        self.assertEqual(result, [1, 2, 3])
        self.assertIsNot(result, items)
        self.assertEqual(
            minimal_reproducer([], lambda xs: bool(xs)), []
        )

    def test_result_is_one_minimal(self) -> None:
        def fails(xs: list) -> bool:
            return sum(xs) >= 10

        result = minimal_reproducer([1, 2, 3, 4, 5], fails)
        self.assertTrue(fails(result))
        for i in range(len(result)):
            reduced = result[:i] + result[i + 1 :]
            self.assertFalse(fails(reduced))


if __name__ == "__main__":
    unittest.main()
