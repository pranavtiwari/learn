import unittest

from bpe import BPETokenizer, get_pair_counts, merge_pair


class TestBPETokenizer(unittest.TestCase):
    def test_pair_counts_and_overlapping_merge(self) -> None:
        self.assertEqual(get_pair_counts([]), {})
        self.assertEqual(get_pair_counts([42]), {})
        self.assertEqual(
            get_pair_counts([1, 2, 1, 2, 3]),
            {(1, 2): 2, (2, 1): 1, (2, 3): 1},
        )
        # Non-overlapping left-to-right merges
        self.assertEqual(merge_pair([1, 1, 1], (1, 1), 256), [256, 1])
        self.assertEqual(merge_pair([1, 1, 1, 1], (1, 1), 256), [256, 256])

    def test_train_rejects_small_vocab(self) -> None:
        tok = BPETokenizer()
        with self.assertRaises(ValueError):
            tok.train("hello", 255)

    def test_lossless_roundtrip_unicode_and_compression(self) -> None:
        corpus = (
            "def add(a, b):\n    return a + b\n" * 40
            + "systems engineering from first principles\n" * 30
            + "🚀 日本語 café\n" * 15
        )
        tok = BPETokenizer()
        tok.train(corpus, vocab_size=320)

        self.assertEqual(len(tok.merges), 64)
        self.assertEqual(len(tok.vocab), 320)

        samples = [
            "",
            "a",
            "def add(x, y):\n    return x + y\n",
            "🚀 日本語 café — unseen emojis 🎉✨!",
            corpus[:300],
        ]
        for s in samples:
            encoded = tok.encode(s)
            decoded = tok.decode(encoded)
            self.assertEqual(decoded, s)

        # Compression ratio check on repetitive corpus
        raw_bytes = len(corpus.encode("utf-8"))
        token_count = len(tok.encode(corpus))
        self.assertLess(
            token_count,
            raw_bytes * 0.6,
            f"expected strong compression (<60% of {raw_bytes} bytes), got {token_count} tokens",
        )

    def test_encode_respects_lowest_merge_rank_priority(self) -> None:
        # Manually craft merges where (b, c) has LOWER rank (256) than (a, b) (257),
        # even though (a, b) appears earlier left-to-right in "abc"!
        tok = BPETokenizer()
        a, b, c = ord("a"), ord("b"), ord("c")
        tok.merges = {
            (b, c): 256,
            (a, b): 257,
            (a, 256): 258,
        }
        tok.vocab[256] = b"bc"
        tok.vocab[257] = b"ab"
        tok.vocab[258] = b"abc"

        # Correct lowest-rank order: "abc" -> [a, bc(256)] -> [abc(258)]
        # Naive left-to-right greedy order would wrongly do [ab(257), c]!
        self.assertEqual(tok.encode("abc"), [258])
        self.assertEqual(tok.decode([258]), "abc")


if __name__ == "__main__":
    unittest.main()
