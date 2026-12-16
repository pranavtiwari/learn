import unittest

from tracing import (
    Span,
    TailSamplingPolicy,
    Tracer,
    build_children,
    critical_path,
    extract_context,
    format_traceparent,
    inject_context,
    is_error_trace,
    parse_traceparent,
    self_time_us,
    should_sample_trace,
    span_context,
    trace_duration_us,
)

TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
SPAN_ID = "00f067aa0ba902b7"


class TestPropagation(unittest.TestCase):
    def test_parse_and_format_roundtrip(self):
        ctx = parse_traceparent(f"00-{TRACE_ID}-{SPAN_ID}-01")
        self.assertEqual(ctx.trace_id, TRACE_ID)
        self.assertTrue(ctx.sampled)
        self.assertEqual(format_traceparent(ctx), f"00-{TRACE_ID}-{SPAN_ID}-01")
        self.assertFalse(parse_traceparent(f"00-{TRACE_ID}-{SPAN_ID}-00").sampled)
        upper = parse_traceparent(f"00-{TRACE_ID.upper()}-{SPAN_ID.upper()}-01")
        self.assertEqual(upper.trace_id, TRACE_ID)

    def test_invalid_headers(self):
        bad = [
            f"01-{TRACE_ID}-{SPAN_ID}-01",
            f"00-{'0' * 32}-{SPAN_ID}-01",
            f"00-{TRACE_ID}-{'0' * 16}-01",
            f"00-{TRACE_ID[:-1]}-{SPAN_ID}-01",
            f"00-{TRACE_ID}-{SPAN_ID}",
            f"00-{TRACE_ID}-{SPAN_ID}-zz",
            f"00-{TRACE_ID}-{SPAN_ID}-01-extra",
            "",
        ]
        for header in bad:
            with self.subTest(header=header):
                with self.assertRaises(ValueError):
                    parse_traceparent(header)

    def test_extract_and_inject(self):
        ctx = extract_context({"TraceParent": f"00-{TRACE_ID}-{SPAN_ID}-01", "x": "y"})
        self.assertEqual(ctx.span_id, SPAN_ID)
        self.assertIsNone(extract_context({"x": "y"}))
        headers = inject_context(ctx, {"x": "y"})
        self.assertEqual(headers["x"], "y")
        self.assertTrue(headers["traceparent"].startswith("00-"))


def make_span(name, span_id, parent_id, start, end, status="ok"):
    return Span(name, TRACE_ID, span_id, parent_id, "svc", start, end, status)


class TestSpans(unittest.TestCase):
    def setUp(self):
        self.root = make_span("root", "0000000000000001", None, 0, 1000)
        self.auth = make_span("auth", "0000000000000002", self.root.span_id, 10, 70)
        self.db = make_span("db", "0000000000000003", self.root.span_id, 70, 970)
        self.pool = make_span("pool", "0000000000000004", self.db.span_id, 80, 200)
        self.ser = make_span("ser", "0000000000000005", self.root.span_id, 980, 1000)
        self.spans = [self.root, self.db, self.pool, self.auth, self.ser]

    def test_children_and_self_time(self):
        children = build_children(self.spans)
        self.assertEqual([s.name for s in children[self.root.span_id]], ["auth", "db", "ser"])
        self.assertEqual(self_time_us(self.root, children[self.root.span_id]), 1000 - (60 + 900 + 20))
        self.assertEqual(self_time_us(self.db, children[self.db.span_id]), 900 - 120)
        self.assertEqual(self_time_us(self.pool, []), 120)

    def test_overlapping_children_union(self):
        a = make_span("a", "0000000000000011", self.root.span_id, 0, 100)
        b = make_span("b", "0000000000000012", self.root.span_id, 50, 150)
        self.assertEqual(self_time_us(self.root, [a, b]), 1000 - 150)

    def test_critical_path_and_duration(self):
        path = critical_path(self.spans)
        self.assertEqual([s.name for s in path], ["root", "db", "pool"])
        self.assertEqual(trace_duration_us(self.spans), 1000)
        self.assertEqual(trace_duration_us([]), 0)
        self.assertEqual(critical_path([]), [])
        dup = self.spans + [self.root]
        with self.assertRaises(ValueError):
            build_children(dup)

    def test_span_validation(self):
        with self.assertRaises(ValueError):
            make_span("bad", "0000000000000009", None, 10, 5)
        with self.assertRaises(ValueError):
            Span("x", "nothex", "0000000000000001", None, "svc", 0, 1, "timeout")

    def test_tracer_deterministic_ids(self):
        tracer = Tracer()
        root = tracer.start_span("root", start_us=0)
        child = tracer.start_span("child", parent=root, start_us=10)
        done_root = tracer.finish_span(root, 100)
        done_child = tracer.finish_span(child, 50, status="error")
        self.assertEqual(child.trace_id, root.trace_id)
        self.assertEqual(child.parent_id, root.span_id)
        self.assertEqual(len(tracer.spans), 2)
        self.assertTrue(is_error_trace(tracer.spans))
        self.assertEqual(span_context(done_child).span_id, child.span_id)
        self.assertEqual(done_root.duration_us, 100)


class TestTailSampling(unittest.TestCase):
    def test_error_and_slow_kept_by_default_policy(self):
        err = [make_span("r", "0000000000000001", None, 0, 10, "error")]
        slow = [make_span("r", "0000000000000001", None, 0, 5000)]
        fast = [make_span("r", "0000000000000001", None, 0, 10)]
        policy = TailSamplingPolicy(keep_all_errors=True, slow_threshold_us=1000, probabilistic_rate=0.0)
        self.assertTrue(should_sample_trace(err, policy))
        self.assertTrue(should_sample_trace(slow, policy))
        self.assertFalse(should_sample_trace(fast, policy))
        self.assertFalse(should_sample_trace([], policy))

    def test_probabilistic_boundaries_and_determinism(self):
        spans = [make_span("r", "0000000000000001", None, 0, 10)]
        self.assertTrue(should_sample_trace(spans, TailSamplingPolicy(True, None, 1.0)))
        self.assertFalse(should_sample_trace(spans, TailSamplingPolicy(False, None, 0.0)))
        mid1 = should_sample_trace(spans, TailSamplingPolicy(False, None, 0.5))
        mid2 = should_sample_trace(spans, TailSamplingPolicy(False, None, 0.5))
        self.assertEqual(mid1, mid2)
        with self.assertRaises(ValueError):
            TailSamplingPolicy(probabilistic_rate=1.5)


if __name__ == "__main__":
    unittest.main()
