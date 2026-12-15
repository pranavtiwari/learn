"""Benchmark for Lesson 09-02: Byte-Pair Encoding (BPE) Tokenizer."""

from __future__ import annotations

import time

from bpe import BPETokenizer


def main() -> None:
    corpus = (
        "Systems engineering combines first-principles algorithms, storage engines, "
        "distributed consensus, and machine learning infrastructure.\n"
    ) * 150

    tok = BPETokenizer()
    t0 = time.perf_counter()
    tok.train(corpus, vocab_size=340)
    t1 = time.perf_counter()

    ids = tok.encode(corpus)
    t2 = time.perf_counter()

    decoded = tok.decode(ids)
    t3 = time.perf_counter()
    assert decoded == corpus

    raw_len = len(corpus.encode("utf-8"))
    print(f"BPETokenizer Benchmark ({raw_len:,} UTF-8 bytes -> {len(ids):,} tokens, ratio={raw_len / len(ids):.2f}x):")
    print(f"  Train (84 merges): {t1 - t0:.4f}s")
    print(f"  Encode:            {t2 - t1:.4f}s ({raw_len / (t2 - t1) / 1024:.1f} KB/s)")
    print(f"  Decode:            {t3 - t2:.4f}s")


if __name__ == "__main__":
    main()
