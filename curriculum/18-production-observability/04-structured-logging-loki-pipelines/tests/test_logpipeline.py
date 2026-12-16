import json
import unittest

from logpipeline import (
    REDACTED,
    LogCollector,
    make_log,
    parse_log_line,
    redact_text,
    redact_value,
    serialize,
)


class TestRedaction(unittest.TestCase):
    def test_text_patterns(self):
        text = "login failed for bob@example.com with password=hunter2 Bearer abc123 AKIAIOSFODNN7EXAMPLE card 4111-1111-1111-1111"
        out = redact_text(text)
        self.assertNotIn("bob@example.com", out)
        self.assertNotIn("hunter2", out)
        self.assertNotIn("abc123", out)
        self.assertNotIn("AKIAIOSFODNN7EXAMPLE", out)
        self.assertNotIn("4111", out)
        self.assertIn(REDACTED, out)

    def test_key_redaction_deep_and_nonmutating(self):
        src = {"api_key": "xyz", "nested": [{"Password": "p", "ok": "hello a@b.com"}], "count": 3}
        out = redact_value(None, src)
        self.assertEqual(out["api_key"], REDACTED)
        self.assertEqual(out["nested"][0]["Password"], REDACTED)
        self.assertEqual(out["nested"][0]["ok"], "hello [EMAIL]")
        self.assertEqual(out["count"], 3)
        self.assertEqual(src["api_key"], "xyz")

    def test_idempotent(self):
        once = redact_text("password=secret123 mail a@b.com")
        self.assertEqual(redact_text(once), once)


class TestEntries(unittest.TestCase):
    def test_make_log_validation(self):
        entry = make_log("INFO", "hello", timestamp=5, trace_id="t1", labels={"app": "web"}, fields={"token": "abc"})
        self.assertEqual(entry["fields"]["token"], REDACTED)
        self.assertEqual(entry["trace_id"], "t1")
        for bad in (
            lambda: make_log("NOTICE", "x"),
            lambda: make_log("INFO", 5),
            lambda: make_log("INFO", "x", labels={"bad key": "v"}),
            lambda: make_log("INFO", "x", labels={"app": 3}),
        ):
            with self.assertRaises(ValueError):
                bad()

    def test_serialize_roundtrip_and_bad_lines(self):
        entry = make_log("WARN", "careful", timestamp=1.5)
        self.assertEqual(parse_log_line(serialize(entry))["message"], "careful")
        for bad in ("not json", "[1,2]", '{"level":"INFO"}', '{"level":"NOPE","message":"x"}'):
            with self.assertRaises(ValueError):
                parse_log_line(bad)
        self.assertEqual(json.loads(serialize(entry))["level"], "WARN")


class TestCollector(unittest.TestCase):
    def setUp(self):
        self.collector = LogCollector()
        self.collector.add(make_log("INFO", "started server", timestamp=0, labels={"app": "web", "env": "prod"}, trace_id="trace-1"))
        self.collector.add(make_log("ERROR", "db timeout for user", timestamp=10, labels={"app": "web", "env": "prod"}, trace_id="trace-1"))
        self.collector.add(make_log("INFO", "started worker", timestamp=20, labels={"app": "worker"}, trace_id="trace-2"))

    def test_query_filters(self):
        c = self.collector
        self.assertEqual(len(c.query(labels={"app": "web"})), 2)
        self.assertEqual(len(c.query(labels={"app": "web", "env": "prod"})), 2)
        self.assertEqual(len(c.query(min_level="ERROR")), 1)
        self.assertEqual(len(c.query(trace_id="trace-1")), 2)
        self.assertEqual(len(c.query(regex=r"db \w+")), 1)
        self.assertEqual(len(c.query(contains="started")), 2)
        self.assertEqual(len(c.query(labels={"app": "web"}, min_level="WARN")), 1)
        with self.assertRaises(ValueError):
            c.query(regex="[unclosed")
        with self.assertRaises(ValueError):
            c.query(min_level="FATAL")

    def test_count_and_rate(self):
        c = self.collector
        self.assertEqual(c.count_over_time(0, 20), 2)
        self.assertEqual(c.count_over_time(0, 21), 3)
        self.assertEqual(c.count_over_time(10, 20, labels={"app": "web"}), 1)
        self.assertAlmostEqual(c.rate(0, 20), 2 / 20)
        with self.assertRaises(ValueError):
            c.rate(10, 10)
        with self.assertRaises(ValueError):
            c.count_over_time(20, 0)

    def test_stored_entries_are_copies_and_redacted(self):
        c = LogCollector()
        c.add_line('{"level":"INFO","message":"mail me at a@b.com password=x9","timestamp":1,"labels":{"app":"web"},"fields":{"secret":"s"}}')
        entries = c.entries
        self.assertIn("[EMAIL]", entries[0]["message"])
        self.assertNotIn("x9", entries[0]["message"])
        self.assertEqual(entries[0]["fields"]["secret"], REDACTED)
        entries[0]["message"] = "tampered"
        self.assertNotEqual(c.entries[0]["message"], "tampered")


if __name__ == "__main__":
    unittest.main()
