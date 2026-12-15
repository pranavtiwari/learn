"""Tests for Lesson 01-06: RadixTrie, InvertedIndex, BM25."""

from __future__ import annotations

import unittest

from searchindex import InvertedIndex, RadixTrie, tokenize


class TestTokenize(unittest.TestCase):
    def test_lowercases_and_splits_on_punctuation(self):
        self.assertEqual(tokenize("Hello, World!"), ["hello", "world"])

    def test_digits_are_kept_with_letters(self):
        self.assertEqual(tokenize("abc123 42 x9"), ["abc123", "42", "x9"])

    def test_punctuation_and_underscores_are_separators(self):
        self.assertEqual(tokenize("foo_bar-baz.qux!"), ["foo", "bar", "baz", "qux"])

    def test_mixed_case_and_whitespace(self):
        self.assertEqual(tokenize("  The   QUICK\nBrown\t"), ["the", "quick", "brown"])

    def test_empty_and_punctuation_only(self):
        self.assertEqual(tokenize(""), [])
        self.assertEqual(tokenize("!!! --- ..."), [])


class TestRadixTrie(unittest.TestCase):
    def test_insert_and_contains(self):
        trie = RadixTrie()
        trie.insert("apple")
        self.assertIn("apple", trie)
        self.assertNotIn("apply", trie)
        self.assertNotIn("appl", trie)
        self.assertNotIn("", trie)

    def test_empty_word_raises(self):
        trie = RadixTrie()
        with self.assertRaises(ValueError):
            trie.insert("")

    def test_edge_split_prefix_word(self):
        # "app" ends in the middle of the "apple" edge created first:
        # inserting it must split that edge without losing "apple".
        trie = RadixTrie()
        trie.insert("apple")
        trie.insert("app")
        self.assertIn("app", trie)
        self.assertIn("apple", trie)
        self.assertEqual(trie.autocomplete("app"), ["app", "apple"])

    def test_edge_split_diverging_word(self):
        trie = RadixTrie()
        for word in ("app", "apple", "apply"):
            trie.insert(word)
        for word in ("app", "apple", "apply"):
            self.assertIn(word, trie)
        self.assertNotIn("appl", trie)
        self.assertNotIn("apples", trie)
        self.assertEqual(trie.autocomplete("appl"), ["apple", "apply"])
        self.assertEqual(trie.autocomplete("app"), ["app", "apple", "apply"])

    def test_insert_longer_after_shorter(self):
        trie = RadixTrie()
        trie.insert("app")
        trie.insert("application")
        self.assertIn("app", trie)
        self.assertIn("application", trie)
        self.assertEqual(trie.autocomplete("appli"), ["application"])

    def test_duplicate_insert_is_idempotent(self):
        trie = RadixTrie()
        trie.insert("apple")
        trie.insert("apple")
        self.assertEqual(len(trie), 1)
        self.assertEqual(list(trie), ["apple"])

    def test_autocomplete_limit_and_nonpositive(self):
        trie = RadixTrie()
        for word in ("app", "apple", "apply", "application", "banana"):
            trie.insert(word)
        self.assertEqual(trie.autocomplete("app", limit=2), ["app", "apple"])
        self.assertEqual(trie.autocomplete("app", limit=0), [])
        self.assertEqual(trie.autocomplete("app", limit=-3), [])

    def test_autocomplete_no_match_and_empty_prefix(self):
        trie = RadixTrie()
        for word in ("banana", "apple", "cherry"):
            trie.insert(word)
        self.assertEqual(trie.autocomplete("xyz"), [])
        self.assertEqual(trie.autocomplete(""), ["apple", "banana", "cherry"])
        self.assertEqual(trie.autocomplete("", limit=2), ["apple", "banana"])

    def test_autocomplete_prefix_ending_mid_edge(self):
        trie = RadixTrie()
        trie.insert("application")
        self.assertEqual(trie.autocomplete("applic"), ["application"])
        self.assertEqual(trie.autocomplete("applicx"), [])
        self.assertNotIn("applic", trie)

    def test_len_and_sorted_iteration(self):
        trie = RadixTrie()
        self.assertEqual(len(trie), 0)
        self.assertEqual(list(trie), [])
        for word in ("pear", "apple", "apply", "app", "banana"):
            trie.insert(word)
        self.assertEqual(len(trie), 5)
        self.assertEqual(list(trie), ["app", "apple", "apply", "banana", "pear"])

    def test_single_character_words(self):
        trie = RadixTrie()
        for word in ("b", "a", "c"):
            trie.insert(word)
        self.assertEqual(list(trie), ["a", "b", "c"])
        self.assertEqual(trie.autocomplete("a"), ["a"])


def _sample_index() -> InvertedIndex:
    index = InvertedIndex()
    index.add_document("d2", "the quick brown fox jumps")
    index.add_document("d1", "the quick fox brown jumps over")
    index.add_document("d3", "lazy dogs sleep all day")
    return index


class TestInvertedIndex(unittest.TestCase):
    def test_postings_sorted_and_absent(self):
        index = _sample_index()
        self.assertEqual(index.postings("quick"), ["d1", "d2"])
        self.assertEqual(index.postings("the"), ["d1", "d2"])
        self.assertEqual(index.postings("nonexistent"), [])

    def test_document_count(self):
        index = _sample_index()
        self.assertEqual(index.document_count, 3)
        index.add_document("d4", "")
        self.assertEqual(index.document_count, 4)

    def test_duplicate_doc_id_raises(self):
        index = _sample_index()
        with self.assertRaises(ValueError):
            index.add_document("d1", "some other text")

    def test_search_and(self):
        index = _sample_index()
        self.assertEqual(index.search_and(["quick", "brown"]), ["d1", "d2"])
        self.assertEqual(index.search_and(["quick", "sleep"]), [])
        self.assertEqual(index.search_and(["quick", "nonexistent"]), [])
        self.assertEqual(index.search_and([]), [])

    def test_search_and_single_term_matches_postings(self):
        index = _sample_index()
        self.assertEqual(index.search_and(["fox"]), index.postings("fox"))

    def test_search_or(self):
        index = _sample_index()
        self.assertEqual(index.search_or(["sleep", "fox"]), ["d1", "d2", "d3"])
        self.assertEqual(index.search_or(["sleep"]), ["d3"])
        self.assertEqual(index.search_or(["nonexistent"]), [])
        self.assertEqual(index.search_or([]), [])

    def test_phrase_order_matters(self):
        index = _sample_index()
        self.assertEqual(index.phrase_search("quick brown"), ["d2"])
        self.assertEqual(index.phrase_search("brown quick"), [])
        self.assertEqual(index.phrase_search("the quick"), ["d1", "d2"])

    def test_phrase_requires_consecutive_positions(self):
        index = InvertedIndex()
        index.add_document("a", "quick red brown fox")
        index.add_document("b", "quick brown fox")
        self.assertEqual(index.phrase_search("quick brown"), ["b"])

    def test_phrase_single_token_and_empty(self):
        index = _sample_index()
        self.assertEqual(index.phrase_search("fox"), ["d1", "d2"])
        self.assertEqual(index.phrase_search(""), [])
        self.assertEqual(index.phrase_search("!!!"), [])

    def test_phrase_tokenizes_case_and_punctuation(self):
        index = _sample_index()
        self.assertEqual(index.phrase_search("Quick, BROWN!"), ["d2"])

    def test_phrase_repeated_tokens(self):
        index = InvertedIndex()
        index.add_document("a", "buffalo buffalo buffalo")
        index.add_document("b", "buffalo")
        self.assertEqual(index.phrase_search("buffalo buffalo"), ["a"])

    def test_index_autocomplete_vocabulary(self):
        index = InvertedIndex()
        index.add_document("d1", "apple application banana apply")
        index.add_document("d2", "apricot banana cherry")
        self.assertEqual(
            index.autocomplete("ap"), ["apple", "application", "apply", "apricot"]
        )
        self.assertEqual(index.autocomplete("appl"), ["apple", "application", "apply"])
        self.assertEqual(index.autocomplete("ap", limit=2), ["apple", "application"])
        self.assertEqual(index.autocomplete("ap", limit=0), [])
        self.assertEqual(index.autocomplete("zzz"), [])

    def test_index_autocomplete_uses_distinct_vocabulary(self):
        index = InvertedIndex()
        index.add_document("d1", "apple apple apple")
        index.add_document("d2", "apple banana")
        self.assertEqual(index.autocomplete("app"), ["apple"])
        self.assertEqual(index.autocomplete(""), ["apple", "banana"])


class TestBM25(unittest.TestCase):
    def _bm25_index(self) -> InvertedIndex:
        index = InvertedIndex()
        # zebra appears in exactly 1 of 4 docs (rare -> high idf) and is
        # repeated in d1; apple appears in 2 docs.
        index.add_document("d1", "zebra zebra zebra apple")
        index.add_document("d2", "apple banana orange pear")
        index.add_document("d3", "banana orange pear grape")
        index.add_document("d4", "banana orange pear grape melon")
        return index

    def test_rare_repeated_term_ranks_first(self):
        index = self._bm25_index()
        results = index.bm25_search("zebra apple")
        self.assertEqual(results[0][0], "d1")
        self.assertIn("d2", [doc for doc, _ in results])

    def test_scores_positive_sorted_descending(self):
        index = self._bm25_index()
        results = index.bm25_search("banana orange pear apple")
        self.assertTrue(results)
        for _, score in results:
            self.assertGreater(score, 0)
        scores = [score for _, score in results]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_empty_query_and_nonexistent_term(self):
        index = self._bm25_index()
        self.assertEqual(index.bm25_search(""), [])
        self.assertEqual(index.bm25_search("nonexistent"), [])

    def test_empty_index(self):
        self.assertEqual(InvertedIndex().bm25_search("anything"), [])

    def test_k_limit_and_nonpositive_k(self):
        index = self._bm25_index()
        top_one = index.bm25_search("banana", k=1)
        self.assertEqual(len(top_one), 1)
        self.assertEqual(index.bm25_search("banana", k=0), [])
        self.assertEqual(index.bm25_search("banana", k=-2), [])

    def test_repeated_query_terms_count_once(self):
        index = self._bm25_index()
        single = index.bm25_search("apple")
        repeated = index.bm25_search("apple apple apple")
        self.assertEqual([d for d, _ in single], [d for d, _ in repeated])
        for (_, s1), (_, s2) in zip(single, repeated):
            self.assertAlmostEqual(s1, s2)

    def test_more_relevant_doc_scores_higher_for_same_term(self):
        index = InvertedIndex()
        index.add_document("short", "target")
        index.add_document("long", "target filler filler filler filler filler")
        index.add_document("other", "unrelated words here now today")
        results = index.bm25_search("target")
        self.assertEqual(results[0][0], "short")


if __name__ == "__main__":
    unittest.main()
