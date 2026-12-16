# Lesson 17-02: LZ77 Sliding Window & Mini-LZ4 Compression

**Track:** `17-compression-info-theory` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min
**Prerequisite:** 17-01, 01-02

> Reference: Huffman (17-01) showed the entropy floor for a symbol-at-a-time code. LZ77 attacks a different redundancy: *repeated substrings*.

---

## 1. Why This Matters

Shannon entropy coding compresses *skewed byte distributions*, but real engineering data—server logs, JSON payloads, source code, HTML, and database pages—has a different kind of redundancy: **repeated substrings**. An order-0 Huffman coder gives `"Authorization: Bearer "` the exact same cost on its hundredth appearance as on its first. Dictionary coding eliminates that repetition directly.

In 1977, Jacob Ziv and Abraham Lempel published the sliding-window construction behind virtually every general-purpose compressor in production today: **DEFLATE** (`gzip`/`zlib`/PNG), **LZ4** (Linux kernel pages, ZFS, RocksDB, Kafka, Parquet), **Snappy**, and **Zstandard** (which pairs an LZ77 front end with FSE entropy coding). LZ4 pushed the design to an extreme—dropping the entropy stage and probing a compact hash table to trade a few percent of ratio for multi-GB/s decompression and hundreds of MB/s compression.

Naive dictionary coding hits two hard systems realities immediately: scanning an entire `window_size` history at every byte is $O(n \cdot W)$ and crawls on large blocks, while an unvalidated decompressor reading a corrupt `(offset, length)` pair can read out of bounds, enter an infinite loop on `offset == 0`, or fail on overlapping runs. In this lesson you build the fast hash-chain match finder and an LZ4-style sequence wire codec (a clean, documented lesson variant—not byte-compatible with the reference LZ4 block format).

---

## 2. Core Mental Model

### 2.1 Sequences, Literals & Overlapping Self-Copies

The LZ77 encoder splits input into a stream of **sequences** (`Token`). Each sequence emits zero or more unmatched **literal** bytes followed by at most one `(offset, match_length)` back-reference into previously emitted bytes:

```text
data:    a b c d | a b c d a b c d | x y
token 0: literals = b"abcd", offset = 4, match_length = 8   (copies "abcdabcd")
token 1: literals = b"xy",   offset = 0, match_length = 0   (final literals-only sequence)
```

Notice Token 0: `match_length` (`8`) is **greater** than `offset` (`4`)! That is completely valid and is the mechanism that compresses run-length repetition (`b"a" * 100` encodes as 1 literal + `(offset=1, match_length=99)`). Because each copied byte extends the output buffer immediately, the decompressor **must copy byte-by-byte**:

```python
for _ in range(match_len):
    out.append(out[-offset])
```

Using a Python slice `out[-offset : -offset + match_len]` fails whenever `offset < match_len` because the later bytes do not exist in `out` yet—one of the classic bugs when implementing LZ77 from scratch. Conversely, during compression, the encoder can extend matches longer than `offset` naturally by comparing `data[cand + length] == data[pos + length]` directly against the input buffer.

### 2.2 Hash Chains: Bounded Longest-Match Search

Scanning every prior byte inside a 4 KB or 64 KB window costs $O(n \cdot W)$. Instead, we index every 4-byte prefix `data[p : p + 4]` in a hash table `heads` backed by a `prev` array that links positions sharing the same 4-byte sequence from newest to oldest:

```text
pos = 40, seq = data[40:44]
  heads[seq] ──► 28 ──prev──► 14 ──prev──► 3 ──prev──► -1
                 │            │            └─ outside window (pos - 3 > window_size): stop
                 └─ probe up to max_chain candidates, keep longest match
```

Every match of length $\ge 4$ must begin with the exact same 4 bytes, so positions outside `heads[seq]` cannot yield a valid match. To keep future chains dense without gaps, when a match of length `best_len` is emitted at `pos`, the encoder inserts every intermediate position `p` in `[pos, min(pos + best_len, n - 3))` before advancing `pos += best_len`. Bounding probes by `max_chain` prevents $O(n^2)$ blowups on adversarial inputs such as 64 KB of identical zero bytes where every position falls in the same chain.

### 2.3 Mini-LZ4 Sequence Wire Format

Each `Token` serializes into a compact byte sequence:

| Field | Encoding |
| :--- | :--- |
| **Token byte** | High nibble `(bits 7..4)` = literal length (`0..15`); low nibble `(bits 3..0)` = `match_length - 4` (`0..15`), or `0` on final literals-only token |
| **Literal-length extension** | Present iff high nibble `== 15`: extra bytes summed onto `15`; each `255` continues, first byte `< 255` terminates |
| **Literals** | `lit_len` raw bytes |
| **Offset** | 2-byte little-endian `u16` (omitted only on the final literals-only sequence at EOF) |
| **Match-length extension** | Present iff a match follows and low nibble `== 15`: `255`-chain encoding for `(match_length - 4) - 15`, placed **after** the offset |

Walk through two concrete encodings:

1. **Standard sequence:** `data = b"abcdabcdabcdxy"` produces `Token(b"abcd", 4, 8)` then `Token(b"xy", 0, 0)`.
   - Token 0: `lit_len = 4`, `match_code = 8 - 4 = 4` → token byte `(4 << 4) | 4 = 0x44`, literals `61 62 63 64`, 2-byte LE offset `04 00`.
   - Token 1: `lit_len = 2`, no match → token byte `(2 << 4) | 0 = 0x20`, literals `78 79`.
   - Compressed blob (10 bytes vs. 14 raw): `44 61 62 63 64 04 00 20 78 79`.
2. **Exact `255` boundary:** Suppose `lit_len = 270`. The high nibble holds `15`, leaving `270 - 15 = 255`. Because `255` is the continuation sentinel, the encoder emits **`0xFF, 0x00`** (not just `0xFF`), so the decoder reads `15 + 255 + 0 = 270` and stops on `< 255`.

Empty input (`b""`) encodes as the single byte `b"\x00"` (zero literals, EOF). Because the low nibble stores `match_length - 4`, `min_match >= 4` is mandatory; matches of 1–3 bytes would cost more than raw literals anyway (2-byte offset + token share).

### 2.4 Failure Modes & Edge Cases

- **Parameter validation in `tokenize`:** Raise `ValueError` if `window_size` is outside `1..65535` (offsets are 2-byte `u16`), `min_match < 4`, `max_chain < 1`, or `max_match < min_match`.
- **Final sequence invariant:** Every non-empty compressed block must end with a literals-only sequence (EOF reached right after literals, with low nibble `== 0`). Even if a match reaches the very end of `data`, `tokenize` appends a trailing `Token(b"", 0, 0)` so the decompressor sees EOF cleanly after the literals section.
- **Corrupt block rejection in `decompress`:** Raise `ValueError` on an empty blob (`b""`), truncated length-extension bytes, truncated literal bytes, truncated 2-byte offset, `offset == 0` or `offset > len(out)` (invalid back-reference), non-zero low nibble on the final literals-only token, or missing final literals-only sequence.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 17-02
```

Open `work/17-02/lz77.py` and implement in pure Python stdlib:

1. **`Token`** — frozen dataclass with `literals: bytes`, `offset: int = 0`, `match_length: int = 0`. Matches satisfy `offset >= 1` and `match_length >= 4`; the final token has `offset == match_length == 0`.
2. **`tokenize(data, window_size=4096, min_match=4, max_match=4096, max_chain=32) -> list[Token]`** — hash-chain longest-match finder per §2.2, validating parameters and ensuring replaying all tokens reproduces `data` byte-for-byte with every offset `<= window_size`.
3. **`compress(data, window_size=4096, max_chain=32) -> bytes`** — serialize `tokenize(...)` output into the mini-LZ4 wire format (§2.3), emitting `b"\x00"` for empty input.
4. **`decompress(blob) -> bytes`** — decode and bounds-check every field per §2.3–2.4, copying matches byte-by-byte to support overlapping `offset < match_length` runs.

Run the automated test suite:

```bash
./learn test 17-02
```

---

## 4. Further Reading

- J. Ziv & A. Lempel, "A Universal Algorithm for Sequential Data Compression" (*IEEE Trans. Information Theory*, 1977) — the original LZ77 sliding-window paper.
- C. E. Shannon, "A Mathematical Theory of Communication" (1948), distilled in [`papers/shannon-information-theory.md`](../../../papers/shannon-information-theory.md) — why statistical redundancy and structural repetition complement each other.
- LZ4 Block Format Specification (Yann Collet) — the production token nibble layout and `255`-chain length encoding this lesson's wire format adapts.
- Y. Collet, "LZ4 and Zstandard: Designing Fast Compressors" — why bounded hash probes and branchless sequence decoding hit multi-GB/s throughput.
