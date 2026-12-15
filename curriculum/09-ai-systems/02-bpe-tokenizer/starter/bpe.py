"""Lesson 09-02: Byte-Pair Encoding (BPE) Tokenizer from Scratch."""

from __future__ import annotations


def get_pair_counts(ids: list[int]) -> dict[tuple[int, int], int]:
    """Count frequency of every adjacent token pair in `ids`."""
    raise NotImplementedError("TODO: implement get_pair_counts")


def merge_pair(ids: list[int], pair: tuple[int, int], new_id: int) -> list[int]:
    """Replace all non-overlapping left-to-right occurrences of `pair` with `new_id`."""
    raise NotImplementedError("TODO: implement merge_pair")


class BPETokenizer:
    """GPT-style byte-level BPE tokenizer."""

    def __init__(self) -> None:
        self.merges: dict[tuple[int, int], int] = {}
        self.vocab: dict[int, bytes] = {i: bytes([i]) for i in range(256)}

    def train(self, text: str, vocab_size: int) -> None:
        """Learn `vocab_size - 256` BPE merges from `text`."""
        raise NotImplementedError("TODO: implement train")

    def encode(self, text: str) -> list[int]:
        """Encode `text` into BPE token IDs using lowest-rank merge order."""
        raise NotImplementedError("TODO: implement encode")

    def decode(self, ids: list[int]) -> str:
        """Decode BPE token IDs back into a UTF-8 string."""
        raise NotImplementedError("TODO: implement decode")
