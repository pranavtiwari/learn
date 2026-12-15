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

    def test_vector_index(self):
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
