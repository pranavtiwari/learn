import unittest

from errortracking import (
    ErrorEvent,
    Frame,
    IssueAggregator,
    SessionRecord,
    detect_spike_buckets,
    fingerprint,
    is_spike,
    normalize_frame,
    normalize_message,
    release_health,
)


def event(**kw):
    base = dict(
        exception_type="ValueError",
        message="bad id 123456789 at 0xdeadBEEF",
        frames=(Frame("parse", "app.parser", "/srv/app/parser.py", 42), Frame("run", "app.main", "/srv/app/main.py", 7)),
        release="1.0",
        timestamp=100.0,
        user_id="u1",
    )
    base.update(kw)
    return ErrorEvent(**base)


class TestNormalization(unittest.TestCase):
    def test_message_and_frame(self):
        out = normalize_message("user a@b.com id 550e8400-e29b-41d4-a716-446655440000 n=1234567 addr 0x1234ABCD")
        self.assertIn("<email>", out)
        self.assertIn("<uuid>", out)
        self.assertIn("<num>", out)
        self.assertIn("<addr>", out)
        self.assertEqual(normalize_frame(Frame("parse", "app.parser", "/a/b/parser.py", 99)), "app.parser.parse@parser.py")
        self.assertEqual(normalize_frame(Frame("run")), "run@")

    def test_fingerprint_ignores_volatile_but_not_shape(self):
        a = event()
        b = event(message="bad id 987654321 at 0xABCDEF12", frames=(Frame("parse", "app.parser", "/other/parser.py", 1000), a.frames[1]))
        self.assertEqual(fingerprint(a), fingerprint(b))
        c = event(exception_type="KeyError")
        self.assertNotEqual(fingerprint(a), fingerprint(c))
        d = event(frames=(Frame("different", "app.parser", "/srv/app/parser.py", 42), a.frames[1]))
        self.assertNotEqual(fingerprint(a), fingerprint(d))

    def test_validation(self):
        with self.assertRaises(ValueError):
            Frame("")
        with self.assertRaises(ValueError):
            Frame("f", line=-1)
        with self.assertRaises(ValueError):
            Frame("f", line=True)
        with self.assertRaises(ValueError):
            ErrorEvent("", "msg")
        with self.assertRaises(ValueError):
            ErrorEvent("E", "")


class TestAggregator(unittest.TestCase):
    def test_grouping_and_counts(self):
        agg = IssueAggregator()
        a = event(timestamp=100.0)
        b = event(message="bad id 111111111 at 0x9999", timestamp=50.0, user_id="u2", release="1.1")
        agg.add(a)
        issue = agg.add(b)
        self.assertEqual(issue.count, 2)
        self.assertEqual(issue.first_seen, 50.0)
        self.assertEqual(issue.last_seen, 100.0)
        self.assertEqual(issue.releases, {"1.0", "1.1"})
        self.assertEqual(issue.users, {"u1", "u2"})
        self.assertEqual(len(agg.issues()), 1)
        agg.add(event(exception_type="KeyError", timestamp=200.0))
        self.assertEqual([i.count for i in agg.issues()], [2, 1])

    def test_regression_after_resolve(self):
        agg = IssueAggregator()
        issue = agg.add(event())
        fp = issue.fingerprint
        agg.resolve(fp, release="1.0")
        self.assertTrue(agg.get(fp).resolved)
        again = agg.add(event(release="1.1", timestamp=300.0))
        self.assertTrue(again.regression)
        self.assertFalse(again.resolved)
        with self.assertRaises(KeyError):
            agg.resolve("nope")
        with self.assertRaises(KeyError):
            agg.get("nope")


class TestReleaseHealth(unittest.TestCase):
    def test_crash_free_rates_dedupe_sessions(self):
        sessions = [
            SessionRecord("1.0", "s1", "u1", False),
            SessionRecord("1.0", "s1", "u1", True),  # duplicate id, crashed wins
            SessionRecord("1.0", "s2", "u2", False),
            SessionRecord("1.0", "s3", "u1", False),
            SessionRecord("1.1", "s9", "u9", False),
        ]
        health = release_health(sessions)
        self.assertEqual([h.release for h in health], ["1.0", "1.1"])
        h = health[0]
        self.assertEqual((h.total_sessions, h.crashed_sessions), (3, 1))
        self.assertAlmostEqual(h.crash_free_rate, 2 / 3)
        self.assertEqual(h.total_users, 2)
        self.assertEqual(h.crash_free_users, 1)  # u1 crashed
        self.assertAlmostEqual(h.crash_free_user_rate, 0.5)
        self.assertEqual(release_health([]), [])

    def test_spikes(self):
        self.assertTrue(is_spike(100, [10, 12, 11, 13]))
        self.assertFalse(is_spike(20, [10, 12, 11, 13]))
        self.assertTrue(is_spike(10, [0, 0, 0]))
        self.assertFalse(is_spike(9, [0, 0, 0]))
        with self.assertRaises(ValueError):
            is_spike(10, [])
        counts = {"a": 10, "b": 11, "c": 12, "d": 500, "e": 9}
        self.assertEqual(detect_spike_buckets(counts), ["d"])


if __name__ == "__main__":
    unittest.main()
