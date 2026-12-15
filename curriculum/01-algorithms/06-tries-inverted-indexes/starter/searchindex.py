"""Lesson 01-06: Radix Trie & Inverted Index with BM25 (starter)."""

from __future__ import annotations

import re
from typing import Iterator


def tokenize(text: str) -> list[str]:
    """Lowercase ``text`` and extract maximal ``[a-z0-9]+`` tokens."""
    raise NotImplementedError("TODO: implement tokenize")


class _Node:
    __slots__ = ("children", "is_terminal")

    def __init__(self) -> None:
        self.children: dict[str, object] = {}
        self.is_terminal = False


class _Edge:
    __slots__ = ("label", "child")

    def __init__(self, label: str, child: _Node) -> None:
        self.label = label
        self.child = child


class RadixTrie:
    """Compressed Patricia (radix) trie with string-labelled edges.

    Edges are split whenever an inserted word diverges from, or ends
    in the middle of, an existing edge label.
    """

    def __init__(self) -> None:
        self._root = _Node()
        self._size = 0

    def insert(self, word: str) -> None:
        """Insert ``word``; raise ``ValueError`` for the empty word."""
        raise NotImplementedError("TODO: implement insert")

    def __contains__(self, word: object) -> bool:
        raise NotImplementedError("TODO: implement __contains__")

    def autocomplete(self, prefix: str, limit: int = 10) -> list[str]:
        """All inserted words with ``prefix``, sorted, capped at ``limit``."""
        raise NotImplementedError("TODO: implement autocomplete")

    def __len__(self) -> int:
        raise NotImplementedError("TODO: implement __len__")

    def __iter__(self) -> Iterator[str]:
        """Yield inserted words in lexicographic order."""
        raise NotImplementedError("TODO: implement __iter__")


class InvertedIndex:
    """Postings-list inverted index over tokenized documents."""

    def __init__(self) -> None:
        self._postings: dict[str, dict[str, list[int]]] = {}
        self._doc_len: dict[str, int] = {}
        self._vocab_trie = RadixTrie()

    @property
    def document_count(self) -> int:
        raise NotImplementedError("TODO: implement document_count")

    def add_document(self, doc_id: str, text: str) -> None:
        """Index ``text`` under ``doc_id``; raise ``ValueError`` if duplicate."""
        raise NotImplementedError("TODO: implement add_document")

    def postings(self, term: str) -> list[str]:
        """Sorted doc_ids containing ``term`` (``[]`` if absent)."""
        raise NotImplementedError("TODO: implement postings")

    def search_and(self, terms: list[str]) -> list[str]:
        """Sorted doc_ids containing ALL ``terms``; empty input -> ``[]``."""
        raise NotImplementedError("TODO: implement search_and")

    def search_or(self, terms: list[str]) -> list[str]:
        """Sorted union of doc_ids containing ANY term."""
        raise NotImplementedError("TODO: implement search_or")

    def phrase_search(self, phrase: str) -> list[str]:
        """Sorted doc_ids where phrase tokens occur consecutively."""
        raise NotImplementedError("TODO: implement phrase_search")

    def bm25_search(self, query: str, k: int = 10) -> list[tuple[str, float]]:
        """Top-``k`` ``(doc_id, score)`` pairs by BM25, best first."""
        raise NotImplementedError("TODO: implement bm25_search")

    def autocomplete(self, prefix: str, limit: int = 10) -> list[str]:
        """Vocabulary terms starting with ``prefix``, sorted, capped."""
        raise NotImplementedError("TODO: implement autocomplete")
