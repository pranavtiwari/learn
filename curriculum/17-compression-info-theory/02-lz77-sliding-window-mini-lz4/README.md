# Lesson 17-02: LZ77 Sliding Window & Mini-LZ4 Compression

**Track:** `17-compression-info-theory` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min
**Prerequisite:** 17-01, 01-02

> Reference: Huffman (17-01) showed the entropy floor for a symbol-at-a-time code. LZ77 attacks a different redundancy: *repeated substrings*.

---

## 1. Why This Matters

Shannon entropy coding compresses *distributions*; dictionary coding compresses *repetition*.
Real data (logs, source code, JSON) is full of repeated substrings, so LZ4, Snappy, Zstandard, and DEFLATE all start from the same idea Jacob Ziv and Abraham Lempel published in 1977: keep a sliding window of recently seen bytes, and when the next bytes match something already in the window, emit a short `(offset, length)` copy instruction instead of the literals. LZ4 pushed this to an extreme — a single hash-table probe per position, no entropy stage — trading ratio for raw speed (multiple GB/s). You will build that fast core: a hash-chain longest-match finder plus the LZ4-style sequence wire format (our own documented variant, not byte-compatible with the reference LZ4 block format).

---

## 2. Core Mental Model

### 2.1 Tokens: literals plus one match

The encoder emits a stream of **sequences**. Each sequence is a run of literal bytes followed by at most one window match:

```text
data:   a b c d | a b c d a b c d | x y
token0: literals="abcd"  offset=4 length=8        (second "abcdabcd")
token1: literals="xy"    (final sequence: no match)
```

Copying is **byte-by-byte from the output**, so a match may overlap itself (`offset < length`): `offset=1, length=100` after `b"a"` replicates `a` one hundred times. This overlap rule is what makes run-heavy data compress so well, and the encoder may legitimately *find* matches longer than their offset by comparing against the original input.

### 2.2 Hash chains find matches without scanning the window

Brute force would compare every window position at every input position — `O(n * window)`. Instead, index positions by their next 4 bytes in a hash table. Positions sharing a 4-byte sequence form a **chain** (linked newest-to-oldest via a `prev` array), and the encoder probes at most `max_chain` candidates per position, keeping the longest match:

```text
pos p, seq = data[p:p+4]
  heads[seq] -> newest candidate --prev--> older --prev--> older ...
  stop after max_chain probes or when candidate leaves the window
```

Every match must start with the same 4 bytes, so candidates outside the chain cannot match at all. Inserting every position of a matched region keeps future chains dense. Candidates older than `window_size` bytes are skipped (offsets must fit the 2-byte field, so `window_size <= 65535`).

### 2.3 Mini-LZ4 sequence wire format

Each sequence is encoded as:

| Field | Encoding |
|---|---|
| token byte | high nibble = literal length, low nibble = `match_length - 4` |
| literal-length extension | if high nibble is 15, extra bytes follow, each `255` continues, the first `< 255` byte ends the sum |
| literals | that many raw bytes |
| match length extension | if a match follows and low nibble is 15, extension bytes (same `255`-chain rule) come *after the offset* |
| offset | 2 bytes little-endian (only when input remains after the literals) |
| match | `match_length` bytes copied byte-by-byte from `output[-offset]` |

The block ends with a literals-only sequence (low nibble 0, no offset). Empty input encodes as the single byte `0x00`. Matches shorter than 4 bytes are never emitted (`min_match >= 4` is required — the low nibble stores `length - 4`).

```text
token=0x44  seq: 4 literals "abcd", offset=0004 (LE), match length 4+4=8  (0x44 low nibble 4)
```

**Edge cases:** `decompress` raises `ValueError` on empty blobs, truncated literals/extensions/offsets, `offset == 0`, or `offset > len(output_so_far)`. `tokenize` raises `ValueError` for `window_size` outside `1..65535`, `min_match < 4`, `max_chain < 1`, or `max_match < min_match`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 17-02
```

Open `work/17-02/lz77.py` and implement:

1. **`Token`** — frozen dataclass with `literals: bytes`, `offset: int = 0`, `match_length: int = 0`. Matches satisfy `offset >= 1` and `match_length >= 4`; the final token has `offset == match_length == 0`.
2. **`tokenize(data, window_size=4096, min_match=4, max_match=4096, max_chain=32) -> list[Token]`** — hash-chain longest-match search as in §2.2. Replaying the tokens (literals, then overlapping byte-by-byte copies) must reproduce `data` exactly, and every match offset must be `<= window_size`.
3. **`compress(data, window_size=4096, max_chain=32) -> bytes`** — serialize `tokenize(...)` output per §2.3.
4. **`decompress(blob) -> bytes`** — decode per §2.3 with the validation rules above.

Run the automated test suite:

```bash
./learn test 17-02
```

---

## 4. Further Reading

- J. Ziv & A. Lempel, "A Universal Algorithm for Sequential Data Compression" (1977) — the original LZ77 sliding-window construction.
- LZ4 block format specification — the production token layout, length-extension rules, and `255`-chain encoding this lesson simplifies.
- R. Collet, "LZ4 framed format and block compression" talks — why a single hash probe beats optimal parsing at GB/s speeds.
