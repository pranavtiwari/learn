"""Tests for lesson 09-06: hybrid RAG retriever, tool loop, evals."""

from __future__ import annotations

import math
import unittest

from rag import (
    AgentLoopError,
    BM25Index,
    EvalCase,
    HybridRetriever,
    Tool,
    ToolExecutor,
    VectorIndex,
    answer_is_grounded,
    cosine_similarity,
    embed_text,
    exact_match,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
    reciprocal_rank_fusion,
    run_eval,
    tokenize,
    validate_tool_args,
)


class TestTokenizeAndBM25(unittest.TestCase):
    def test_tokenize_lowercases_and_extracts_alnum(self):
        self.assertEqual(tokenize("Hello, WORLD! a1 B-2"), ["hello", "world", "a1", "b", "2"])

    def _bm25(self) -> BM25Index:
        idx = BM25Index()
        idx.add_document("a", "the cat sat on the mat")
        idx.add_document("b", "dogs chase cats in parks")
        idx.add_document("c", "quantum entanglement enables teleportation")
        return idx

    def test_bm25_finds_unique_terms(self):
        idx = self._bm25()
        hits = idx.search("cat")
        self.assertEqual([d for d, _ in hits], ["a"])
        self.assertGreater(hits[0][1], 0)
        hits = idx.search("quantum teleportation")
        self.assertEqual([d for d, _ in hits], ["c"])

    def test_bm25_duplicate_and_edge_cases(self):
        idx = self._bm25()
        with self.assertRaises(ValueError):
            idx.add_document("a", "again")
        self.assertEqual(idx.search("cat", k=0), [])
        self.assertEqual(idx.search("cat", k=-3), [])
        self.assertEqual(idx.search(""), [])
        self.assertEqual(idx.search("nonexistentterm"), [])
        self.assertEqual(BM25Index().search("cat"), [])

    def test_bm25_quantitative_idf_tf_saturation_and_length_norm(self):
        # 1) IDF differentiation & exact BM25 score check
        idx = BM25Index()
        idx.add_document("d1", "common rare")
        idx.add_document("d2", "common other")
        idx.add_document("d3", "common third")
        # N=3, avgdl=2.0. "common" df=3, "rare" df=1.
        # For d1 on query "common": dl=2 == avgdl, norm=1, tf=1 -> score = idf("common")
        hits_common = dict(idx.search("common", k=3))
        hits_rare = dict(idx.search("rare", k=3))
        expected_idf_common = math.log(1.0 + (3 - 3 + 0.5) / (3 + 0.5))
        expected_idf_rare = math.log(1.0 + (3 - 1 + 0.5) / (1 + 0.5))
        self.assertAlmostEqual(hits_common["d1"], expected_idf_common, places=9)
        self.assertAlmostEqual(hits_rare["d1"], expected_idf_rare, places=9)
        self.assertGreater(hits_rare["d1"], hits_common["d1"])

        # 2) TF saturation (k1=1.5): equal length docs with tf=1, tf=2, tf=10
        idx_tf = BM25Index()
        idx_tf.add_document("t1", "alpha pad1 pad2 pad3 pad4 pad5 pad6 pad7 pad8 pad9")
        idx_tf.add_document("t2", "alpha alpha pad1 pad2 pad3 pad4 pad5 pad6 pad7 pad8")
        idx_tf.add_document("t10", " ".join(["alpha"] * 10))
        tf_scores = dict(idx_tf.search("alpha", k=3))
        k1 = 1.5
        self.assertGreater(tf_scores["t2"], tf_scores["t1"])
        self.assertGreater(tf_scores["t10"], tf_scores["t2"])
        # Ratio t2 / t1 with equal dl=avgdl=10: (2*(k1+1)/(2+k1)) / (1*(k1+1)/(1+k1))
        expected_tf_ratio = (2.0 / (2.0 + k1)) / (1.0 / (1.0 + k1))
        self.assertAlmostEqual(tf_scores["t2"] / tf_scores["t1"], expected_tf_ratio, places=9)
        # Sublinear saturation: going 1->10 gives less than 2.5x, not 10x
        self.assertLess(tf_scores["t10"] / tf_scores["t1"], 2.5)

        # 3) Length normalization (b=0.75): short vs long doc both with tf=1
        idx_len = BM25Index()
        idx_len.add_document("short", "target")
        idx_len.add_document("long", "target f1 f2 f3 f4 f5 f6 f7 f8 f9")
        len_scores = dict(idx_len.search("target", k=2))
        avgdl = (1 + 10) / 2.0
        b = 0.75
        norm_short = 1.0 - b + b * (1 / avgdl)
        norm_long = 1.0 - b + b * (10 / avgdl)
        expected_len_ratio = (1.0 + k1 * norm_long) / (1.0 + k1 * norm_short)
        self.assertGreater(len_scores["short"], len_scores["long"])
        self.assertAlmostEqual(len_scores["short"] / len_scores["long"], expected_len_ratio, places=9)


class TestEmbeddings(unittest.TestCase):
    def test_deterministic_and_normalized(self):
        v1 = embed_text("apple banana apple")
        v2 = embed_text("apple banana apple")
        self.assertEqual(v1, v2)
        self.assertEqual(len(v1), 128)
        norm = math.sqrt(sum(x * x for x in v1))
        self.assertAlmostEqual(norm, 1.0)

    def test_empty_text_is_zero_vector(self):
        v = embed_text("")
        self.assertEqual(len(v), 128)
        self.assertTrue(all(x == 0.0 for x in v))

    def test_cosine_identical_disjoint_and_zero(self):
        self.assertAlmostEqual(
            cosine_similarity(embed_text("apple"), embed_text("apple")), 1.0
        )
        # Verified: md5 buckets of "apple" (62) and "banana" (63) mod 128
        # do not collide, so disjoint single-token texts score exactly 0.
        self.assertEqual(
            cosine_similarity(embed_text("apple"), embed_text("banana")), 0.0
        )
        self.assertEqual(cosine_similarity(embed_text(""), embed_text("apple")), 0.0)
        self.assertEqual(cosine_similarity([0.0, 0.0], [1.0, 2.0]), 0.0)
        with self.assertRaises(ValueError):
            cosine_similarity([1.0, 0.0], [1.0, 0.0, 0.0])

    def test_vector_index(self):
        with self.assertRaises(ValueError):
            VectorIndex(dim=0)
        idx = VectorIndex()
        idx.add_document("fruit", "apple")
        idx.add_document("pet", "dog")
        hits = idx.search("apple")
        self.assertEqual(hits[0][0], "fruit")
        self.assertAlmostEqual(hits[0][1], 1.0)
        # "zebra" buckets disjointly from both single-token docs -> filtered.
        self.assertEqual(idx.search("zebra"), [])
        self.assertEqual(idx.search("apple", k=0), [])
        with self.assertRaises(ValueError):
            idx.add_document("fruit", "pear")


class TestRRFAndHybrid(unittest.TestCase):
    def test_rrf_hand_computed(self):
        fused = reciprocal_rank_fusion([["a", "b", "c"], ["b", "a", "d"]], k=60)
        # a and b tie at 1/61 + 1/62 -> doc_id order; c and d tie at 1/63.
        self.assertEqual([d for d, _ in fused], ["a", "b", "c", "d"])
        scores = dict(fused)
        self.assertAlmostEqual(scores["a"], 1 / 61 + 1 / 62)
        self.assertAlmostEqual(scores["b"], 1 / 61 + 1 / 62)
        self.assertAlmostEqual(scores["c"], 1 / 63)
        self.assertAlmostEqual(scores["d"], 1 / 63)

    def test_rrf_dedupes_within_one_ranking(self):
        fused = reciprocal_rank_fusion([["a", "a", "b"]], k=60)
        self.assertEqual([d for d, _ in fused], ["a", "b"])
        self.assertAlmostEqual(dict(fused)["a"], 1 / 61)
        self.assertAlmostEqual(dict(fused)["b"], 1 / 62)
        with self.assertRaises(ValueError):
            reciprocal_rank_fusion([["a"]], k=-1)

    def _hybrid(self) -> HybridRetriever:
        h = HybridRetriever()
        h.add_document("d1", "quokka quokka marsupial australia herbivore")
        h.add_document("d2", "elephant elephant savanna grazer africa")
        h.add_document("d3", "python programming interpreter runtime bytes")
        return h

    def test_hybrid_rare_term_top1(self):
        h = self._hybrid()
        hits = h.search("quokka")
        self.assertEqual(hits[0][0], "d1")
        hits = h.search("elephant savanna")
        self.assertEqual(hits[0][0], "d2")
        self.assertEqual(h.search("quokka", k=0), [])

    def test_hybrid_exposes_indexes_and_dup_rejected(self):
        bm25, vector = BM25Index(), VectorIndex()
        h = HybridRetriever(bm25=bm25, vector=vector)
        self.assertIs(h.bm25, bm25)
        self.assertIs(h.vector, vector)
        h.add_document("x", "apple banana")
        with self.assertRaises(ValueError):
            h.add_document("x", "other text")

        # Validate both indexes before mutating either
        bm25_2, vector_2 = BM25Index(), VectorIndex()
        vector_2.add_document("only_vec", "apple")
        h2 = HybridRetriever(bm25=bm25_2, vector=vector_2)
        with self.assertRaises(ValueError):
            h2.add_document("only_vec", "pear")
        self.assertEqual(h2.bm25.search("pear"), [])


def _double_tool(calls: list[int]) -> Tool:
    def double(n: int) -> int:
        calls.append(n)
        return 2 * n

    return Tool(
        name="double",
        description="Double an integer.",
        parameters={
            "type": "object",
            "properties": {"n": {"type": "integer"}},
            "required": ["n"],
        },
        func=double,
    )


class TestValidateToolArgs(unittest.TestCase):
    def setUp(self):
        self.tool = Tool(
            name="probe",
            description="probe",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "count": {"type": "integer"},
                    "ratio": {"type": "number"},
                    "flag": {"type": "boolean"},
                },
                "required": ["name", "count"],
            },
            func=lambda **kw: None,
        )

    def test_valid_args(self):
        args = {"name": "x", "count": 3, "ratio": 1.5, "flag": True}
        self.assertEqual(validate_tool_args(self.tool, args), [])
        # plain int is accepted for "number"
        self.assertEqual(validate_tool_args(self.tool, {"name": "x", "count": 3, "ratio": 2}), [])

    def test_missing_required(self):
        errors = validate_tool_args(self.tool, {})
        self.assertTrue(any("missing" in e and "name" in e for e in errors))
        self.assertTrue(any("missing" in e and "count" in e for e in errors))

    def test_unknown_property(self):
        errors = validate_tool_args(self.tool, {"name": "x", "count": 1, "bogus": 1})
        self.assertTrue(any("unknown" in e and "bogus" in e for e in errors))

    def test_type_mismatches_including_bool_as_int(self):
        cases = [
            {"name": 5, "count": 1},
            {"name": "x", "count": "3"},
            {"name": "x", "count": 3.0},  # float is not an integer
            {"name": "x", "count": True},  # bool is not an integer
            {"name": "x", "count": 1, "ratio": True},  # bool is not a number
            {"name": "x", "count": 1, "ratio": "1.5"},
            {"name": "x", "count": 1, "flag": 1},  # int is not a boolean
        ]
        for args in cases:
            with self.subTest(args=args):
                self.assertNotEqual(validate_tool_args(self.tool, args), [])

    def test_non_string_keys_and_untyped_property(self):
        tool = Tool(
            name="flex",
            description="flex",
            parameters={
                "type": "object",
                "properties": {
                    "1": {"type": "string"},
                    "any_val": {"description": "no type constraint"},
                },
                "required": [],
            },
            func=lambda **kw: None,
        )
        # Non-string key must produce an error even if str(key) is in properties
        errors = validate_tool_args(tool, {1: "hello"})
        self.assertNotEqual(errors, [])
        # Property omitting "type" accepts any value
        self.assertEqual(validate_tool_args(tool, {"any_val": 42}), [])
        self.assertEqual(validate_tool_args(tool, {"any_val": [1, 2]}), [])


class TestToolExecutor(unittest.TestCase):
    def _scripted(self, script):
        snapshots: list[list[dict]] = []
        it = iter(script)

        def model_fn(messages):
            snapshots.append([dict(m) for m in messages])
            return next(it)

        return model_fn, snapshots

    def test_invalid_then_fixed_args_func_called_once(self):
        calls: list[int] = []
        executor = ToolExecutor({"double": _double_tool(calls)}, max_steps=5)
        model_fn, snapshots = self._scripted(
            [
                {"type": "tool_call", "name": "double", "args": {"n": "oops"}},
                {"type": "tool_call", "name": "double", "args": {"n": 21}},
                {"type": "final", "content": "done"},
            ]
        )
        result = executor.run(model_fn)
        self.assertEqual(result.final_content, "done")
        self.assertEqual(result.steps, 3)
        self.assertEqual(result.tool_calls, [("double", {"n": 21}, 42)])
        self.assertEqual(calls, [21])  # invalid call never reached func
        # Second model call saw the validation error fed back.
        self.assertIn("invalid arguments", snapshots[1][0]["error"])
        # Third model call saw the successful tool result.
        self.assertEqual(snapshots[2][1]["result"], 42)

    def test_unknown_tool_then_final(self):
        calls: list[int] = []
        executor = ToolExecutor({"double": _double_tool(calls)})
        model_fn, snapshots = self._scripted(
            [
                {"type": "tool_call", "name": "nope", "args": {}},
                {"type": "final", "content": "ok"},
            ]
        )
        result = executor.run(model_fn)
        self.assertEqual(result.final_content, "ok")
        self.assertEqual(result.steps, 2)
        self.assertEqual(result.tool_calls, [])
        self.assertEqual(calls, [])
        self.assertIn("unknown tool", snapshots[1][0]["error"])

    def test_max_steps_exceeded_raises(self):
        calls: list[int] = []
        executor = ToolExecutor({"double": _double_tool(calls)}, max_steps=3)
        model_fn, _ = self._scripted(
            [{"type": "tool_call", "name": "double", "args": {"n": "bad"}}] * 3
        )
        with self.assertRaises(AgentLoopError) as ctx:
            executor.run(model_fn)
        self.assertEqual(ctx.exception.steps, 3)
        self.assertEqual(calls, [])

    def test_immediate_final(self):
        executor = ToolExecutor({})
        model_fn, _ = self._scripted([{"type": "final", "content": "hi"}])
        result = executor.run(model_fn)
        self.assertEqual((result.final_content, result.steps, result.tool_calls), ("hi", 1, []))

    def test_malformed_responses_tool_exception_and_validation(self):
        with self.assertRaises(ValueError):
            ToolExecutor({}, max_steps=-1)

        calls: list[int] = []
        executor = ToolExecutor({"double": _double_tool(calls)}, max_steps=5)
        model_fn, snapshots = self._scripted(
            [
                "not a mapping",  # type: ignore[list-item]
                {"type": "mystery"},
                {"type": "tool_call", "name": "double", "args": [1, 2]},
                {"type": "final", "content": "recovered"},
            ]
        )
        result = executor.run(model_fn)
        self.assertEqual(result.final_content, "recovered")
        self.assertEqual(result.steps, 4)
        self.assertEqual(len(snapshots[3]), 3)
        self.assertIn("invalid model response", snapshots[1][0]["error"])
        self.assertIn("unsupported response type", snapshots[2][1]["error"])
        self.assertIn("invalid arguments", snapshots[3][2]["error"])

        def boom() -> None:
            raise RuntimeError("tool crashed")

        bomb_tool = Tool(
            name="boom",
            description="boom",
            parameters={"type": "object", "properties": {}, "required": []},
            func=boom,
        )
        exec_boom = ToolExecutor({"boom": bomb_tool}, max_steps=3)
        fn_boom, _ = self._scripted([{"type": "tool_call", "name": "boom", "args": {}}])
        with self.assertRaises(RuntimeError):
            exec_boom.run(fn_boom)


class TestMetrics(unittest.TestCase):
    def test_recall_precision_rr_hand_values(self):
        retrieved = ["a", "b", "c", "d"]
        relevant = {"b", "d"}
        self.assertAlmostEqual(recall_at_k(retrieved, relevant, 2), 0.5)
        self.assertAlmostEqual(recall_at_k(retrieved, relevant, 4), 1.0)
        self.assertAlmostEqual(precision_at_k(retrieved, relevant, 4), 0.5)
        self.assertAlmostEqual(precision_at_k(retrieved, relevant, 2), 0.5)
        self.assertAlmostEqual(reciprocal_rank(retrieved, "b"), 0.5)
        self.assertAlmostEqual(reciprocal_rank(retrieved, "a"), 1.0)
        self.assertEqual(reciprocal_rank(retrieved, "z"), 0.0)

    def test_metric_edge_cases(self):
        self.assertEqual(recall_at_k(["a"], set(), 5), 0.0)
        with self.assertRaises(ValueError):
            precision_at_k(["a"], {"a"}, 0)
        with self.assertRaises(ValueError):
            recall_at_k(["a"], {"a"}, 0)

    def test_exact_match_normalizes(self):
        self.assertTrue(exact_match("  Hello   World ", "hello world"))
        self.assertFalse(exact_match("hello world", "hello mars"))

    def test_grounded(self):
        contexts = ["the quokka is a marsupial from australia"]
        self.assertTrue(answer_is_grounded("quokka marsupial australia", contexts))
        self.assertFalse(answer_is_grounded("quokka elephant", contexts))
        self.assertFalse(answer_is_grounded("", contexts))
        self.assertFalse(answer_is_grounded("a is my", contexts))  # no len>=3 tokens


class TestRunEval(unittest.TestCase):
    def test_run_eval_hand_computed(self):
        rankings = {"q1": ["a", "b", "c"], "q2": ["x", "z"]}
        cases = [
            EvalCase("q1", frozenset({"b"})),
            EvalCase("q2", frozenset({"x", "y"})),
        ]
        report = run_eval(lambda q: rankings[q], cases, k=5)
        self.assertEqual(report.n_cases, 2)
        self.assertAlmostEqual(report.mean_recall_at_k, (1.0 + 0.5) / 2)
        self.assertAlmostEqual(report.mrr, (0.5 + 1.0) / 2)
        self.assertAlmostEqual(report.pass_rate, 0.5)
        self.assertEqual(report.per_case[0]["query"], "q1")
        self.assertTrue(report.per_case[0]["passed"])
        self.assertFalse(report.per_case[1]["passed"])
        self.assertEqual(report.per_case[0]["retrieved"], ["a", "b", "c"])

    def test_run_eval_empty_cases(self):
        report = run_eval(lambda q: [], [])
        self.assertEqual(
            (report.mean_recall_at_k, report.mrr, report.pass_rate, report.n_cases, report.per_case),
            (0.0, 0.0, 0.0, 0, ()),
        )
        with self.assertRaises(ValueError):
            run_eval(lambda q: [], [], k=0)

    def test_run_eval_k_truncation_and_empty_relevant(self):
        cases = [EvalCase("q1", frozenset({"a", "b"}))]
        report = run_eval(lambda q: ["x", "a", "b"], cases, k=1)
        self.assertEqual(report.mean_recall_at_k, 0.0)
        self.assertEqual(report.mrr, 0.0)
        self.assertEqual(report.pass_rate, 0.0)
        self.assertFalse(report.per_case[0]["passed"])
        self.assertEqual(report.per_case[0]["retrieved"], ["x", "a", "b"])

        empty_rel_report = run_eval(lambda q: ["a"], [EvalCase("q", frozenset())], k=3)
        self.assertEqual(empty_rel_report.mean_recall_at_k, 0.0)
        self.assertEqual(empty_rel_report.mrr, 0.0)
        self.assertEqual(empty_rel_report.pass_rate, 0.0)
        self.assertFalse(empty_rel_report.per_case[0]["passed"])

    def test_run_eval_on_hybrid_corpus(self):
        h = HybridRetriever()
        h.add_document("d1", "quokka quokka marsupial australia herbivore nocturnal")
        h.add_document("d2", "elephant elephant savanna herbivore grazer africa")
        h.add_document("d3", "python programming language interpreter runtime bytes")
        cases = [
            EvalCase("quokka marsupial", frozenset({"d1"})),
            EvalCase("elephant savanna", frozenset({"d2"})),
            EvalCase("python programming", frozenset({"d3"})),
        ]
        report = run_eval(lambda q: [d for d, _ in h.search(q, k=5)], cases, k=5)
        self.assertAlmostEqual(report.mean_recall_at_k, 1.0)
        self.assertAlmostEqual(report.mrr, 1.0)
        self.assertAlmostEqual(report.pass_rate, 1.0)


if __name__ == "__main__":
    unittest.main()
