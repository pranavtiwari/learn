"""Lesson 09-06 Starter: Deterministic RAG, tool agents, evals.

Implement every stub below.  See README.md for the full contracts:
BM25 (k1=1.5, b=0.75), MD5-hashing embeddings, RRF fusion, a
schema-validated bounded tool loop, and Recall@k/MRR/grounding
metrics.  Stdlib only, Python 3.9+.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field


def tokenize(text: str) -> list[str]:
    """Lowercase ``text`` and extract maximal ``[a-z0-9]+`` tokens."""
    raise NotImplementedError("TODO: implement tokenize")


class BM25Index:
    """BM25 index over tokenized documents."""

    def __init__(self) -> None:
        self._doc_len: dict[str, int] = {}
        self._term_freqs: dict[str, dict[str, int]] = {}

    def add_document(self, doc_id: str, text: str) -> None:
        """Index ``text`` under ``doc_id``; ``ValueError`` on duplicate."""
        raise NotImplementedError("TODO: implement BM25Index.add_document")

    def search(self, query: str, k: int = 10) -> list[tuple[str, float]]:
        """Top-``k`` by BM25 score > 0; ties by ``doc_id``; ``k<=0`` -> ``[]``."""
        raise NotImplementedError("TODO: implement BM25Index.search")


def embed_text(text: str, dim: int = 128) -> list[float]:
    """Deterministic MD5-hashing embedding, L2-normalized (zero stays zero)."""
    raise NotImplementedError("TODO: implement embed_text")


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosine similarity; ``0.0`` if either vector has zero norm."""
    raise NotImplementedError("TODO: implement cosine_similarity")


class VectorIndex:
    """Exact cosine search over hashing embeddings."""

    def __init__(self, dim: int = 128) -> None:
        if dim <= 0:
            raise ValueError("dim must be positive")
        self.dim = dim
        self._vectors: dict[str, list[float]] = {}

    def add_document(self, doc_id: str, text: str) -> None:
        """Store the embedding of ``text``; ``ValueError`` on duplicate."""
        raise NotImplementedError("TODO: implement VectorIndex.add_document")

    def search(self, query: str, k: int = 10) -> list[tuple[str, float]]:
        """Top-``k`` by cosine > 0; ties by ``doc_id``; ``k<=0`` -> ``[]``."""
        raise NotImplementedError("TODO: implement VectorIndex.search")


def reciprocal_rank_fusion(
    rankings: list[list[str]], k: int = 60
) -> list[tuple[str, float]]:
    """RRF: score = sum of 1/(k+rank), 1-based, deduped per ranking."""
    raise NotImplementedError("TODO: implement reciprocal_rank_fusion")


class HybridRetriever:
    """BM25 + vector retrieval fused with RRF; exposes ``.bm25``/``.vector``."""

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
        """Add ``text`` to both indexes."""
        raise NotImplementedError("TODO: implement HybridRetriever.add_document")

    def search(self, query: str, k: int = 5) -> list[tuple[str, float]]:
        """Fuse full rankings of both indexes via RRF; top ``k``."""
        raise NotImplementedError("TODO: implement HybridRetriever.search")


@dataclass(frozen=True)
class Tool:
    """A callable tool with a minimal JSON-Schema-like ``parameters`` dict."""

    name: str
    description: str
    parameters: dict
    func: Callable[..., object]


def validate_tool_args(tool: Tool, args: Mapping) -> list[str]:
    """Return validation error strings; empty list means valid."""
    raise NotImplementedError("TODO: implement validate_tool_args")


class AgentLoopError(Exception):
    """Raised when the bounded agent loop exhausts ``max_steps`` (``.steps``)."""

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
    """Bounded tool-calling loop around a caller-supplied ``model_fn``."""

    def __init__(self, tools: dict[str, Tool], max_steps: int = 5) -> None:
        if max_steps < 0:
            raise ValueError("max_steps must be non-negative")
        self.tools: dict[str, Tool] = dict(tools)
        self.max_steps = max_steps

    def run(self, model_fn: Callable[[list[dict]], Mapping]) -> AgentResult:
        """Drive ``model_fn(messages)`` until a ``final`` response."""
        raise NotImplementedError("TODO: implement ToolExecutor.run")


def recall_at_k(retrieved: Sequence[str], relevant: Collection[str], k: int) -> float:
    """``|relevant ∩ retrieved[:k]| / |relevant|``; empty relevant -> 0.0."""
    raise NotImplementedError("TODO: implement recall_at_k")


def precision_at_k(retrieved: Sequence[str], relevant: Collection[str], k: int) -> float:
    """``|relevant ∩ retrieved[:k]| / k``; ``k<=0`` raises ``ValueError``."""
    raise NotImplementedError("TODO: implement precision_at_k")


def reciprocal_rank(retrieved: Sequence[str], relevant: str) -> float:
    """``1/rank`` of first hit for ``relevant``; ``0.0`` if absent."""
    raise NotImplementedError("TODO: implement reciprocal_rank")


def exact_match(prediction: str, gold: str) -> bool:
    """Normalized (lower/strip/collapse whitespace) exact match."""
    raise NotImplementedError("TODO: implement exact_match")


def answer_is_grounded(answer: str, contexts: Sequence[str]) -> bool:
    """True iff every len>=3 token of ``answer`` appears in contexts."""
    raise NotImplementedError("TODO: implement answer_is_grounded")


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
    """Aggregate Recall@k / MRR / pass rate over ``cases``."""
    raise NotImplementedError("TODO: implement run_eval")
