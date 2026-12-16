# Lesson 17-04: Burrows-Wheeler Transform (BWT), Move-to-Front & Block Sorting (Mini bzip2)

**Track:** `17-compression-info-theory` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min
**Prerequisite:** 17-01

> Reference: 17-01's Huffman stage only helps on skewed byte histograms. BWT creates skew where none existed — bzip2's whole trick.

---

## 1. Why This Matters

Plain English or source code has a nearly flat byte histogram, so Huffman alone gains little. The Burrows-Wheeler transform (1994) is a *reversible permutation* that clusters bytes by their following context: identical contexts end up adjacent, runs of the same byte appear, and the byte histogram becomes irrelevant — what matters is now locality. Move-to-front (MTF) turns those runs into long strings of zeros, a zero-run stage encodes the runs compactly (bzip2's RUNA/RUNB), and a final Huffman stage (17-01) squeezes the resulting small alphabet. That pipeline — BWT → MTF → RLE → Huffman — is exactly bzip2, and the same clustering idea powers `bzip2`, `pbzip2`, and context-mixing compressors everywhere.

---

## 2. Core Mental Model

### 2.1 BWT by rotation sorting

Write all rotations of the block, sort them lexicographically, and keep only the **last column** plus the row index of the original string (the *primary index*). No sentinel byte is used in this lesson:

```text
data = "banana"          primary index = 3
rotations sorted:        last column:
  abanan
  anaban
  ananab
  banana  <- primary index 3 (the original)
  nabana
  nanaba
last column = "nnbaaa"
```

Bytes with similar following contexts cluster: all the `a`s (preceded by `n` in sorted order surroundings) bunch together. The transform is a permutation — same multiset of bytes — so it compresses nothing by itself; it *reorders* redundancy into runs.

### 2.2 Inverting with the LF-mapping in O(N)

Sorting the last column gives the first column `F`. The i-th occurrence of a byte in `L` (last column) and the i-th occurrence of that same byte in `F` are the *same original byte* (stability of the sort). That bijection is the **LF-mapping**: `LF[i] = first_index_of(L[i])_in_F + occurrence_rank(i)`. Starting at the primary index and repeatedly applying LF walks the original string backwards, one byte per step — no rotation matrix needed on decode.

### 2.3 MTF, zero runs, Huffman

- **MTF:** maintain the list `0..255`; output each byte's current index, then move it to the front. A repeated byte right after itself costs `0`; bytes in a clustered run cost small numbers.
- **RLE:** zero-runs (length `z >= 1`) are encoded in bijective binary with tokens `0` (RUNA, contributes `1 * 2^k`) and `1` (RUNB, contributes `2 * 2^k`) at digit `k`. A non-zero MTF index `v` becomes token `v + 1` (range 2..256), so the token alphabet is `0..256`.
- **Huffman:** canonical codes (17-01) over token frequencies; the header stores only code *lengths*.

Mini-bzip2 wire format:

| Offset | Size | Field |
|---|---|---|
| 0 | 4 | primary index, u32 big-endian |
| 4 | 4 | RLE token count, u32 big-endian |
| 8 | 257 | Huffman code length per token `0..256` (0 = unused) |
| 265 | rest | canonical-code bitstream, MSB-first |

**Edge cases:** empty input → `(b"", 0)` from `bwt_encode`, and `compress` emits an all-zero-length header. `bwt_decode` raises `ValueError` for a primary index outside the block. `mtf_decode`/`rle_decode` raise `ValueError` on out-of-range indices/tokens; `decompress` raises `ValueError` on truncated headers/streams or invalid codewords.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 17-04
```

Open `work/17-04/bwt.py` and implement:

1. **BWT** — `bwt_encode(data) -> (last_column, primary_index)` and `bwt_decode(last_column, primary_index) -> bytes` via the LF-mapping.
2. **MTF** — `mtf_encode(data) -> list[int]`, `mtf_decode(indices) -> bytes` (initial list `0..255`).
3. **Zero-run stage** — `rle_encode(indices) -> list[int]`, `rle_decode(tokens) -> list[int]` with tokens: `0`=RUNA, `1`=RUNB, `v+1` for non-zero MTF index `v`.
4. **Pipeline** — `compress(data) -> bytes` / `decompress(blob) -> bytes` per the wire-format table; `decompress` rebuilds canonical Huffman codes from the stored lengths.

Run the automated test suite:

```bash
./learn test 17-04
```

---

## 4. Further Reading

- M. Burrows & D. J. Wheeler, "A Block-sorting Lossless Data Compression Algorithm" (1994) — the original DEC report: rotation sorting, MTF, and the LF inversion.
- J. Seward, "bzip2 and libbzip2" documentation — the production pipeline (RUNA/RUNB digits, multiple Huffman tables) this lesson simplifies to one table.
- M. Schindler, "Bounds on the BWT" and the sa-bwt literature — why clustering works and when rotation sorting degenerates.
