"""Lesson 01-06 Reference Solution: Radix Trie & Inverted Index with BM25."""

from __future__ import annotations

import math
import re
from typing import Iterator

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase ``text`` and extract maximal ``[a-z0-9]+`` tokens."""
    return _TOKEN_RE.findall(text.lower())


class _Node:
    __slots__ = ("children", "is_terminal")

    def __init__(self) -> None:
        # Keyed by the first character of each edge label.
        self.children: dict[str, _Edge] = {}
        self.is_terminal = False


class _Edge:
    __slots__ = ("label", "child")

    def __init__(self, label: str, child: _Node) -> None:
        self.label = label
        self.child = child


def _common_prefix_len(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


class RadixTrie:
    """Compressed Patricia (radix) trie.

    Edges are labelled with strings (not single characters) and an edge
    is *split* whenever an inserted word diverges from, or ends in the
    middle of, an existing edge label.  Every terminal node corresponds
    to exactly one inserted word.
    """

    def __init__(self) -> None:
        self._root = _Node()
        self._size = 0

    def __len__(self) -> int:
        return self._size

    def __contains__(self, word: object) -> bool:
        if not isinstance(word, str) or not word:
            return False
        node = self._root
        remaining = word
        while remaining:
            edge = node.children.get(remaining[0])
            if edge is None or not remaining.startswith(edge.label):
                return False
            remaining = remaining[len(edge.label):]
            node = edge.child
        return node.is_terminal

    def insert(self, word: str) -> None:
        """Insert ``word``; raise ``ValueError`` for the empty word.

        Re-inserting an existing word is a no-op.
        """
        if not word:
            raise ValueError("cannot insert empty word")
        node = self._root
        remaining = word
        while True:
            if not remaining:
                if not node.is_terminal:
                    node.is_terminal = True
                    self._size += 1
                return
            key = remaining[0]
            edge = node.children.get(key)
            if edge is None:
                leaf = _Node()
                leaf.is_terminal = True
                node.children[key] = _Edge(remaining, leaf)
                self._size += 1
                return
            common = _common_prefix_len(edge.label, remaining)
            if common == len(edge.label):
                # Edge fully consumed; descend (or terminate at its child).
                node = edge.child
                remaining = remaining[common:]
                continue
            # Partial match: split the edge at ``common``.
            split = _Node()
            suffix = edge.label[common:]
            split.children[suffix[0]] = _Edge(suffix, edge.child)
            rest = remaining[common:]
            if not rest:
                split.is_terminal = True
                self._size += 1
            else:
                leaf = _Node()
                leaf.is_terminal = True
                split.children[rest[0]] = _Edge(rest, leaf)
                self._size += 1
            node.children[key] = _Edge(edge.label[:common], split)
            return

    def _collect(self, node: _Node, prefix: str, out: list[str],
                 limit: int | None) -> None:
        if node.is_terminal:
            out.append(prefix)
            if limit is not None and len(out) >= limit:
                return
        for key in sorted(node.children):
            edge = node.children[key]
            self._collect(edge.child, prefix + edge.label, out, limit)
            if limit is not None and len(out) >= limit:
                return

    def __iter__(self) -> Iterator[str]:
        words: list[str] = []
        self._collect(self._root, "", words, None)
        return iter(words)

    def autocomplete(self, prefix: str, limit: int = 10) -> list[str]:
        """All inserted words starting with ``prefix``, sorted, capped."""
        if limit <= 0:
            return []
        node = self._root
        path = ""
        remaining = prefix
        # Walk to the node/subtree representing ``prefix``; the prefix
        # may end in the middle of an edge label.
        while True:
            if not remaining:
                start_node, start_path = node, path
                break
            edge = node.children.get(remaining[0])
            if edge is None:
                return []
            if len(remaining) <= len(edge.label):
                if not edge.label.startswith(remaining):
                    return []
                start_node, start_path = edge.child, path + edge.label
                break
            if not remaining.startswith(edge.label):
                return []
            path += edge.label
            remaining = remaining[len(edge.label):]
            node = edge.child
        out: list[str] = []
        self._collect(start_node, start_path, out, limit)
        return out


class InvertedIndex:
    """Postings-list inverted index over tokenized documents.

    For each term the index stores ``{doc_id: [positions]}`` with
    positions in increasing (document) order, plus each document's
    length (in tokens) for BM25 length normalisation.  A
    :class:`RadixTrie` over the vocabulary powers prefix autocomplete.
    """

    def __init__(self) -> None:
        self._postings: dict[str, dict[str, list[int]]] = {}
        self._doc_len: dict[str, int] = {}
        self._vocab_trie = RadixTrie()

    @property
    def document_count(self) -> int:
        return len(self._doc_len)

    def add_document(self, doc_id: str, text: str) -> None:
        """Index ``text`` under ``doc_id``; ``ValueError`` if duplicate."""
        if doc_id in self._doc_len:
            raise ValueError(f"duplicate doc_id: {doc_id!r}")
        tokens = tokenize(text)
        self._doc_len[doc_id] = len(tokens)
        for pos, tok in enumerate(tokens):
            per_doc = self._postings.setdefault(tok, {})
            if doc_id not in per_doc:
                per_doc[doc_id] = []
                if len(per_doc) == 1:
                    self._vocab_trie.insert(tok)
            per_doc[doc_id].append(pos)

    def postings(self, term: str) -> list[str]:
        """Sorted doc_ids containing ``term`` (``[]`` if absent)."""
        per_doc = self._postings.get(term.lower())
        if not per_doc:
            return []
        return sorted(per_doc)

    @staticmethod
    def _intersect(a: list[str], b: list[str]) -> list[str]:
        """Two-pointer intersection of two sorted lists."""
        i = j = 0
        out: list[str] = []
        while i < len(a) and j < len(b):
            if a[i] == b[j]:
                out.append(a[i])
                i += 1
                j += 1
            elif a[i] < b[j]:
                i += 1
            else:
                j += 1
        return out

    def search_and(self, terms: list[str]) -> list[str]:
        """Sorted doc_ids containing ALL ``terms``; empty input -> ``[]``."""
        if not terms:
            return []
        result: list[str] | None = None
        for term in terms:
            docs = self.postings(term)
            if not docs:
                return []
            result = docs if result is None else self._intersect(result, docs)
        return result or []

    def search_or(self, terms: list[str]) -> list[str]:
        """Sorted union of doc_ids containing ANY term."""
        seen: set[str] = set()
        for term in terms:
            seen.update(self.postings(term))
        return sorted(seen)

    def phrase_search(self, phrase: str) -> list[str]:
        """Sorted doc_ids where the phrase tokens occur consecutively."""
        tokens = tokenize(phrase)
        if not tokens:
            return []
        if len(tokens) == 1:
            return self.postings(tokens[0])
        per_term = [self._postings.get(tok) for tok in tokens]
        if any(p is None for p in per_term):
            return []
        assert per_term[0] is not None
        matches: list[str] = []
        for doc_id in sorted(per_term[0]):
            position_sets = []
            ok = True
            for per_doc in per_term:
                assert per_doc is not None
                positions = per_doc.get(doc_id)
                if positions is None:
                    ok = False
                    break
                position_sets.append(set(positions))
            if not ok:
                continue
            for start in position_sets[0]:
                if all((start + offset) in position_sets[offset]
                       for offset in range(1, len(tokens))):
                    matches.append(doc_id)
                    break
        return matches

    def bm25_search(self, query: str, k: int = 10) -> list[tuple[str, float]]:
        """Top-``k`` documents by BM25 score, best first.

        ``k1 = 1.5``, ``b = 0.75``,
        ``idf = ln(1 + (N - df + 0.5) / (df + 0.5))`` and the usual
        term-frequency saturation with document-length normalisation.
        Ties break by ascending ``doc_id``.
        """
        if k <= 0 or self.document_count == 0:
            return []
        terms = list(dict.fromkeys(tokenize(query)))
        if not terms:
            return []
        n_docs = self.document_count
        avgdl = sum(self._doc_len.values()) / n_docs
        k1, b = 1.5, 0.75
        scores: dict[str, float] = {}
        for term in terms:
            per_doc = self._postings.get(term)
            if not per_doc:
                continue
            df = len(per_doc)
            idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
            for doc_id, positions in per_doc.items():
                tf = len(positions)
                dl = self._doc_len[doc_id]
                if avgdl > 0:
                    norm = 1.0 - b + b * dl / avgdl
                else:
                    norm = 1.0
                score = idf * (tf * (k1 + 1.0)) / (tf + k1 * norm)
                scores[doc_id] = scores.get(doc_id, 0.0) + score
        ranked = [(doc, s) for doc, s in scores.items() if s > 0]
        ranked.sort(key=lambda item: (-item[1], item[0]))
        return ranked[:k]

    def autocomplete(self, prefix: str, limit: int = 10) -> list[str]:
        """Vocabulary terms starting with ``prefix``, sorted, capped."""
        return self._vocab_trie.autocomplete(prefix.lower(), limit)
