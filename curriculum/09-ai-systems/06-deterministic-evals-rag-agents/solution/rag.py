"""Lesson 09-06 Reference Solution: Deterministic RAG, tool agents, evals.

Everything is deterministic and stdlib-only: BM25 (mirroring lesson
01-06 conventions), an MD5-hashing embedding (not a learned model),
Reciprocal Rank Fusion, a schema-validated bounded tool loop driven
by a caller-supplied ``model_fn``, and Recall@k / MRR / grounding
metrics suitable for CI.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase ``text`` and extract maximal ``[a-z0-9]+`` tokens."""
    return _TOKEN_RE.findall(text.lower())


# ---------------------------------------------------------------------------
# Sparse retrieval: BM25
# ---------------------------------------------------------------------------


class BM25Index:
    """BM25 index: ``k1=1.5``, ``b=0.75``,
    ``idf = ln(1 + (N - df + 0.5) / (df + 0.5))`` (as in lesson 01-06).
    """

    def __init__(self) -> None:
        self._doc_len: dict[str, int] = {}
        self._term_freqs: dict[str, dict[str, int]] = {}

    def add_document(self, doc_id: str, text: str) -> None:
        """Index ``text`` under ``doc_id``; ``ValueError`` on duplicate."""
        if doc_id in self._doc_len:
            raise ValueError(f"duplicate doc_id: {doc_id!r}")
        tokens = tokenize(text)
        self._doc_len[doc_id] = len(tokens)
        for tok in tokens:
            per_doc = self._term_freqs.setdefault(tok, {})
            per_doc[doc_id] = per_doc.get(doc_id, 0) + 1

    def search(self, query: str, k: int = 10) -> list[tuple[str, float]]:
        """Top-``k`` by BM25 score; only scores > 0; ties by ``doc_id``.

        ``k <= 0`` returns ``[]``.
        """
        if k <= 0 or not self._doc_len:
            return []
        terms = list(dict.fromkeys(tokenize(query)))
        if not terms:
            return []
        n_docs = len(self._doc_len)
        avgdl = sum(self._doc_len.values()) / n_docs
        k1, b = 1.5, 0.75
        scores: dict[str, float] = {}
        for term in terms:
            per_doc = self._term_freqs.get(term)
            if not per_doc:
                continue
            df = len(per_doc)
            idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
            for doc_id, tf in per_doc.items():
                dl = self._doc_len[doc_id]
                norm = 1.0 - b + b * dl / avgdl if avgdl > 0 else 1.0
                score = idf * (tf * (k1 + 1.0)) / (tf + k1 * norm)
                scores[doc_id] = scores.get(doc_id, 0.0) + score
        ranked = [(doc, s) for doc, s in scores.items() if s > 0]
        ranked.sort(key=lambda item: (-item[1], item[0]))
        return ranked[:k]


# ---------------------------------------------------------------------------
# Dense-ish retrieval: deterministic hashing embeddings
# ---------------------------------------------------------------------------


def embed_text(text: str, dim: int = 128) -> list[float]:
    """Deterministic hashing embedding of ``text`` into ``dim`` floats.

    Each token increments the bucket
    ``int(md5(token)[:8], 16) % dim``; the vector is then L2-normalized
    (a zero vector, e.g. for empty text, stays zero).  This has *no*
    learned semantics -- similar words are dissimilar unless they share
    tokens (or collide in a bucket) -- which is exactly why it pairs
    with BM25 rather than replacing it.  ``dim <= 0`` raises
    ``ValueError``.
    """
    if dim <= 0:
        raise ValueError("dim must be positive")
    vec = [0.0] * dim
    for token in tokenize(text):
        idx = int(hashlib.md5(token.encode()).hexdigest()[:8], 16) % dim
        vec[idx] += 1.0
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosine similarity; ``0.0`` when either vector has zero norm."""
    if len(a) != len(b):
        raise ValueError(f"vectors must have equal length, got {len(a)} and {len(b)}")
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class VectorIndex:
    """Exact cosine search over hashing embeddings."""

    def __init__(self, dim: int = 128) -> None:
        if dim <= 0:
            raise ValueError("dim must be positive")
        self.dim = dim
        self._vectors: dict[str, list[float]] = {}

    def add_document(self, doc_id: str, text: str) -> None:
        """Store the embedding of ``text``; ``ValueError`` on duplicate."""
        if doc_id in self._vectors:
            raise ValueError(f"duplicate doc_id: {doc_id!r}")
        self._vectors[doc_id] = embed_text(text, self.dim)

    def search(self, query: str, k: int = 10) -> list[tuple[str, float]]:
        """Top-``k`` by cosine to the query embedding.

        Documents scoring ``<= 0`` are filtered out (disjoint-token
        documents normally score exactly 0).  Ties break by ascending
        ``doc_id``; ``k <= 0`` returns ``[]``.
        """
        if k <= 0:
            return []
        query_vec = embed_text(query, self.dim)
        scored = [
            (doc_id, cosine_similarity(query_vec, vec))
            for doc_id, vec in self._vectors.items()
        ]
        ranked = [(doc, s) for doc, s in scored if s > 0]
        ranked.sort(key=lambda item: (-item[1], item[0]))
        return ranked[:k]


# ---------------------------------------------------------------------------
# Fusion
# ---------------------------------------------------------------------------


def reciprocal_rank_fusion(
    rankings: list[list[str]], k: int = 60
) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion over doc-id rankings.

    ``score(doc) = sum over rankings of 1 / (k + rank)`` with 1-based
    ranks.  A document repeated within one ranking counts once, at its
    first rank in that ranking (compacting subsequent ranks).
    Sorted by ``(-score, doc_id)``.  ``k < 0`` raises ``ValueError``.
    """
    if k < 0:
        raise ValueError("k must be non-negative")
    scores: dict[str, float] = {}
    for ranking in rankings:
        seen: set[str] = set()
        deduped: list[str] = []
        for doc_id in ranking:
            if doc_id not in seen:
                seen.add(doc_id)
                deduped.append(doc_id)
        for rank0, doc_id in enumerate(deduped):
            rank = rank0 + 1
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    ranked = list(scores.items())
    ranked.sort(key=lambda item: (-item[1], item[0]))
    return ranked


class HybridRetriever:
    """BM25 + hashing-vector retrieval fused with RRF.

    ``bm25`` / ``vector`` default to fresh empty indexes when ``None``;
    provided indexes are used as-is and exposed as ``.bm25`` /
    ``.vector``.  ``add_document`` validates against both indexes first
    so a rejected add changes neither.
    """

    def __init__(
        self,
        bm25: BM25Index | None = None,
        vector: VectorIndex | None = None,
        rrf_k: int = 60,
    ) -> None:
        if rrf_k < 0:
            raise ValueError("rrf_k must be non-negative")
        self.bm25 = bm25 if bm25 is not None else BM25Index()
        self.vector = vector if vector is not None else VectorIndex()
        self.rrf_k = rrf_k

    def add_document(self, doc_id: str, text: str) -> None:
        if doc_id in self.bm25._doc_len or doc_id in self.vector._vectors:
            raise ValueError(f"duplicate doc_id: {doc_id!r}")
        self.bm25.add_document(doc_id, text)
        self.vector.add_document(doc_id, text)

    def search(self, query: str, k: int = 5) -> list[tuple[str, float]]:
        """Fuse the full positive-score rankings of both indexes with
        RRF and return the top ``k``.  ``k <= 0`` returns ``[]``."""
        if k <= 0:
            return []
        bm25_k = len(self.bm25._doc_len)
        vec_k = len(self.vector._vectors)
        bm25_ranking = [doc for doc, _ in self.bm25.search(query, k=bm25_k)] if bm25_k else []
        vector_ranking = [doc for doc, _ in self.vector.search(query, k=vec_k)] if vec_k else []
        return reciprocal_rank_fusion(
            [bm25_ranking, vector_ranking], k=self.rrf_k
        )[:k]


# ---------------------------------------------------------------------------
# Schema-validated tool calling
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Tool:
    """A callable tool with a minimal JSON-Schema-like contract.

    ``parameters`` looks like::

        {"type": "object",
         "properties": {"count": {"type": "integer"}},
         "required": ["count"]}

    Property types are ``"string"``, ``"number"``, ``"integer"`` and
    ``"boolean"``.
    """

    name: str
    description: str
    parameters: dict
    func: Callable[..., object]


def _type_ok(expected: str, value: object) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        # bool is an int subclass but is never a valid integer arg.
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    return True  # unknown schema types are not policed here


def validate_tool_args(tool: Tool, args: Mapping) -> list[str]:
    """Validate ``args`` against ``tool.parameters``; ``[]`` means valid.

    Errors cover (in this order): missing required properties (in
    schema ``required`` order), unknown properties (sorted), and type
    mismatches (in schema ``properties`` order).  ``bool`` is rejected
    for ``integer``/``number``; plain ``int`` is accepted for
    ``number``; a ``float`` is never accepted for ``integer``.
    """
    schema = tool.parameters or {}
    properties: Mapping = schema.get("properties") or {}
    required: Sequence = schema.get("required") or []
    errors: list[str] = []
    for name in required:
        if name not in args:
            errors.append(f"missing required property: {name}")
    non_str_keys = [k for k in args if not isinstance(k, str)]
    for k in sorted(non_str_keys, key=repr):
        errors.append(f"non-string property key: {k!r}")
    for name in sorted(k for k in args if isinstance(k, str)):
        if name not in properties:
            errors.append(f"unknown property: {name}")
    for name, spec in properties.items():
        if name not in args:
            continue
        spec_dict = spec or {}
        if "type" in spec_dict and spec_dict["type"] is not None:
            expected = spec_dict["type"]
            if not _type_ok(str(expected), args[name]):
                errors.append(
                    f"property '{name}' must be of type {expected}, "
                    f"got {type(args[name]).__name__}"
                )
    return errors


class AgentLoopError(Exception):
    """Raised when the bounded agent loop exhausts ``max_steps``."""

    def __init__(
        self,
        message: str = "agent loop exceeded max_steps",
        steps: int = 0,
        messages: list[dict] | None = None,
    ) -> None:
        super().__init__(message)
        self.steps = steps
        self.messages: list[dict] = list(messages) if messages is not None else []


@dataclass
class AgentResult:
    final_content: str
    steps: int
    tool_calls: list[tuple[str, dict, object]] = field(default_factory=list)


class ToolExecutor:
    """Bounded tool-calling loop around a caller-supplied model fn.

    ``model_fn(messages)`` returns either
    ``{"type": "final", "content": ...}`` (loop ends) or
    ``{"type": "tool_call", "name": ..., "args": {...}}``.  Tool
    results and *validation/unknown-tool errors* are fed back as
    ``{"role": "tool", ...}`` messages so the model can retry within
    the step budget; the tool function is never called with invalid
    arguments.  ``steps`` counts ``model_fn`` invocations.  If the
    tool function itself raises, that exception propagates.  Exceeding
    ``max_steps`` model calls raises :class:`AgentLoopError`.
    """

    def __init__(self, tools: dict[str, Tool], max_steps: int = 5) -> None:
        if max_steps < 0:
            raise ValueError("max_steps must be non-negative")
        self.tools: dict[str, Tool] = dict(tools)
        self.max_steps = max_steps

    def run(self, model_fn: Callable[[list[dict]], Mapping]) -> AgentResult:
        messages: list[dict] = []
        calls: list[tuple[str, dict, object]] = []
        steps = 0
        for _ in range(self.max_steps):
            steps += 1
            resp = model_fn(messages)
            if not isinstance(resp, Mapping):
                messages.append(
                    {
                        "role": "tool",
                        "error": f"invalid model response: {resp!r}",
                    }
                )
                continue
            resp_type = resp.get("type")
            if resp_type == "final":
                return AgentResult(
                    str(resp.get("content", "")), steps, list(calls)
                )
            if resp_type != "tool_call":
                messages.append(
                    {
                        "role": "tool",
                        "error": f"unsupported response type: {resp_type!r}",
                    }
                )
                continue
            name = resp.get("name")
            tool = self.tools.get(name) if isinstance(name, str) else None
            if tool is None:
                messages.append(
                    {
                        "role": "tool",
                        "name": name,
                        "error": f"unknown tool: {name}",
                    }
                )
                continue
            args = resp.get("args", {})
            if not isinstance(args, Mapping):
                messages.append(
                    {
                        "role": "tool",
                        "name": name,
                        "error": "invalid arguments: args must be an object",
                    }
                )
                continue
            errors = validate_tool_args(tool, args)
            if errors:
                messages.append(
                    {
                        "role": "tool",
                        "name": name,
                        "error": "invalid arguments: " + "; ".join(errors),
                    }
                )
                continue
            result = tool.func(**dict(args))
            calls.append((name, dict(args), result))
            messages.append({"role": "tool", "name": name, "result": result})
        raise AgentLoopError(
            f"agent loop exceeded max_steps={self.max_steps}",
            steps=steps,
            messages=messages,
        )


# ---------------------------------------------------------------------------
# Evaluation metrics
# ---------------------------------------------------------------------------


def recall_at_k(
    retrieved: Sequence[str], relevant: Collection[str], k: int
) -> float:
    """``|relevant ∩ retrieved[:k]| / |relevant|``.

    Empty ``relevant`` returns ``0.0`` (documented convention).
    ``k <= 0`` raises ``ValueError``.
    """
    if k <= 0:
        raise ValueError("k must be positive")
    rel = set(relevant)
    if not rel:
        return 0.0
    hits = len(set(retrieved[:k]) & rel)
    return hits / len(rel)


def precision_at_k(
    retrieved: Sequence[str], relevant: Collection[str], k: int
) -> float:
    """``|relevant ∩ retrieved[:k]| / k``.  ``k <= 0`` raises ``ValueError``."""
    if k <= 0:
        raise ValueError("k must be positive")
    hits = len(set(retrieved[:k]) & set(relevant))
    return hits / k


def reciprocal_rank(retrieved: Sequence[str], relevant: str) -> float:
    """``1 / rank`` of the first hit for ``relevant`` (1-based), else ``0.0``."""
    for i, doc_id in enumerate(retrieved):
        if doc_id == relevant:
            return 1.0 / (i + 1)
    return 0.0


def _reciprocal_rank_any(retrieved: Sequence[str], relevant: Collection[str]) -> float:
    rel = set(relevant)
    for i, doc_id in enumerate(retrieved):
        if doc_id in rel:
            return 1.0 / (i + 1)
    return 0.0


def exact_match(prediction: str, gold: str) -> bool:
    """Case/whitespace-insensitive exact match."""
    norm = lambda s: " ".join(s.lower().split())
    return norm(prediction) == norm(gold)


def answer_is_grounded(answer: str, contexts: Sequence[str]) -> bool:
    """True iff every content token of ``answer`` appears in the contexts.

    Content tokens are ``[a-z0-9]+`` tokens of length >= 3.  An answer
    with no content tokens is *not* grounded.
    """
    tokens = [t for t in tokenize(answer) if len(t) >= 3]
    if not tokens:
        return False
    context_tokens: set[str] = set()
    for ctx in contexts:
        context_tokens.update(tokenize(ctx))
    return all(t in context_tokens for t in tokens)


@dataclass(frozen=True)
class EvalCase:
    query: str
    relevant: frozenset[str]

    def __post_init__(self) -> None:
        object.__setattr__(self, "relevant", frozenset(self.relevant))


@dataclass(frozen=True)
class EvalReport:
    mean_recall_at_k: float
    mrr: float
    pass_rate: float
    n_cases: int
    per_case: tuple[dict, ...]


def run_eval(
    search_fn: Callable[[str], list[str]],
    cases: Sequence[EvalCase],
    k: int = 5,
) -> EvalReport:
    """Run ``search_fn`` over ``cases`` and aggregate Recall@k / MRR.

    Per case, recall and reciprocal rank (first hit of *any* relevant
    doc) are computed over ``retrieved[:k]``; a case passes iff
    ``relevant ⊆ set(retrieved[:k])``.  Each ``per_case`` dict is
    ``{"query", "recall", "rr", "passed", "retrieved"}`` where
    ``retrieved`` is the full ranking returned by ``search_fn``.
    An empty case list yields zeroed aggregates.
    """
    if k <= 0:
        raise ValueError("k must be positive")
    per_case: list[dict] = []
    recalls: list[float] = []
    rrs: list[float] = []
    for case in cases:
        retrieved = list(search_fn(case.query))
        topk = retrieved[:k]
        recall = recall_at_k(topk, case.relevant, k)
        rr = _reciprocal_rank_any(topk, case.relevant)
        passed = bool(case.relevant) and set(case.relevant).issubset(set(topk))
        recalls.append(recall)
        rrs.append(rr)
        per_case.append(
            {
                "query": case.query,
                "recall": recall,
                "rr": rr,
                "passed": passed,
                "retrieved": retrieved,
            }
        )
    n = len(cases)
    if n == 0:
        return EvalReport(0.0, 0.0, 0.0, 0, ())
    return EvalReport(
        mean_recall_at_k=sum(recalls) / n,
        mrr=sum(rrs) / n,
        pass_rate=sum(1 for c in per_case if c["passed"]) / n,
        n_cases=n,
        per_case=tuple(per_case),
    )
