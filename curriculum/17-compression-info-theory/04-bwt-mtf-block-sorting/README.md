# Lesson 17-04: Burrows-Wheeler Transform (BWT), Move-to-Front & Block Sorting (Mini bzip2)

**Track:** `17-compression-info-theory` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min
**Prerequisite:** 17-01

> Reference: 17-01's Huffman stage only helps on skewed byte histograms. BWT creates skew where none existed — bzip2's whole trick.

---

## 1. Why This Matters

Plain English prose, JSON, and source code have relatively flat byte histograms, so order-0 Huffman coding (Lesson 17-01) rarely beats ~4.5–5.0 bits/byte on its own. Yet text is deeply predictable once you look at **context**: after `"th"`, `'e'` appears far more often than `'z'`; after `"return "`, identifiers or literals follow. Instead of storing an expensive explicit $k$-th order Markov table, Michael Burrows and David Wheeler asked a remarkable question in 1994: *what if we reversibly permute the block so bytes sharing the same following context sit right next to each other?*

That permutation—the **Burrows–Wheeler Transform (BWT)**—compresses **nothing** on its own (it preserves the exact multiset of bytes), yet transforms contextual predictability into local **runs of identical bytes**. Passing BWT's output through **Move-to-Front (MTF)** turns runs into long streaks of `0`s, a **bijective zero-run coder (`RUNA`/`RUNB`)** collapses those streaks into two tokens, and a final **canonical Huffman** stage compresses the heavily skewed token stream. That four-stage pipeline (`BWT -> MTF -> RLE -> Huffman`) is the core of **`bzip2`**, while the BWT + LF-mapping primitive itself also powers modern bioinformatics read aligners (**Bowtie**, **BWA**) for compressed substring indexing!

Building every stage from scratch teaches two non-obvious traps: forgetting how the **LF-mapping** lets you invert BWT in $O(N)$ time without ever reconstructing the $N \times N$ rotation matrix, and why ordinary binary run-length encoding needs length prefixes whereas bzip2's bijective base-2 (`RUNA`/`RUNB`) encodes arbitrary zero runs inline with zero delimiters.

---

## 2. Core Mental Model

### 2.1 BWT: Sorting Cyclic Rotations to Cluster Contexts

Given a block `data` of length $N$ (with no sentinel byte in this lesson), form all $N$ cyclic rotations `data[i:] + data[:i]`, sort them lexicographically, and output `(last_column, primary_index)` where `last_column` is the final byte of each sorted row and `primary_index` is the row index of the original rotation (`i == 0`):

```text
data = b"banana"    (N = 6)

sorted rotations:         last column L:
  0: abanan                 n
  1: anaban                 n
  2: ananab                 b
  3: banana  <-- orig (3)   a
  4: nabana                 a
  5: nanaba                 a

output: last_column = b"nnbaaa",  primary_index = 3
```

Look at `L = b"nnbaaa"`: all three `'a'`s clustered together at the bottom and both `'n'`s clustered at the top, even though `"banana"` had no adjacent repeats! On megabyte-scale text blocks, every rotation starting with `"he "` groups together, so `L` sees `"tttttttssssww..."`—long homogeneous runs ripe for compression.

### 2.2 Inverting BWT in O(N) via the LF-Mapping

Sorting `L` gives the first column `F` (`b"aaabnn"`). Why can we reconstruct `data` from `(L, primary_index)` alone without knowing the middle columns? Every row in the matrix is a cyclic rotation, so the byte `L[i]` immediately **precedes** `F[i]` in the original string. Crucially, the **same-rank property** holds: the $k$-th occurrence of byte $c$ in `L` is the *exact same byte position in `data`* as the $k$-th occurrence of $c$ in `F`, because rotating rows ending in $c$ right by 1 moves $c$ into `F` while preserving the lexicographical order of their suffixes!

Define `LF[i] = starts[L[i]] + rank_of_L[i]` where `starts[c]` is the first index of byte `c` in `F` and `rank_of_L[i]` counts prior occurrences of `L[i]` in `L[0..i-1]`. Starting at `idx = primary_index` (the row ending with `data[-1]`) and stepping `idx = LF[idx]` walks the original string **backwards** in $O(N)$ time:

```text
L = "nnbaaa",  F = "aaabnn",  starts = {'a':0, 'b':3, 'n':4}
LF = [4, 5, 3, 0, 1, 2]     (n0->4, n1->5, b0->3, a0->0, a1->1, a2->2)

Walk backwards from idx = 3 (k = 5 down to 0):
  k=5: L[3]='a', next=LF[3]=0    k=2: L[1]='n', next=LF[1]=5
  k=4: L[0]='n', next=LF[0]=4    k=1: L[5]='a', next=LF[5]=2
  k=3: L[4]='a', next=LF[4]=1    k=0: L[2]='b', next=LF[2]=3  => "banana"
```

### 2.3 Move-to-Front & Bijective Zero-Run RLE

- **Move-to-Front (`mtf_encode` / `mtf_decode`):** Maintain a list initialized to `[0, 1, ..., 255]`. For each byte `b`, output its current position `idx`, pop it from `idx`, and insert it at index `0`. Repeating a byte emits `0`; alternating between two recently seen bytes emits `1`; rare transitions emit small integers near the front. On `b"nnbaaa"`, the three `'a'`s become `['a'_idx, 0, 0]`.
- **Bijective zero-run RLE (`rle_encode` / `rle_decode`):** Standard binary cannot encode runs inline without a length header because leading zeros are ambiguous. `bzip2` instead encodes each positive zero-run length $z \ge 1$ in **bijective base-2** (LSB-first) using two tokens: **`0` (`RUNA`, weight $1 \cdot 2^k$)** and **`1` (`RUNB`, weight $2 \cdot 2^k$)**. Any non-zero MTF index $v \in [1, 255]$ shifts up by 1 to token **`v + 1`** (`2..256`), giving a 257-symbol token alphabet `0..256`:

```text
z = 1: [0]      (1*1)          z = 4: [1, 0]   (2*1 + 1*2)
z = 2: [1]      (2*1)          z = 5: [0, 1]   (1*1 + 2*2)
z = 3: [0, 0]   (1*1 + 1*2)    z = 6: [1, 1]   (2*1 + 2*2)
```

Every positive run length maps uniquely, with no ambiguity against non-zero tokens `>= 2`.

### 2.4 Canonical Huffman & Mini-bzip2 Wire Format

Tokens `0..256` are compressed with a single canonical Huffman table (see Lesson 17-01) built with deterministic tie-breaking `(freq, min_token, insertion_seq)`. The serialized block header stores only code *lengths*, never tree pointers:

| Offset | Size | Field |
| :--- | :--- | :--- |
| `0` | `4` bytes | `primary_index` (`u32` big-endian) |
| `4` | `4` bytes | `token_count` (`u32` big-endian) |
| `8` | `257` bytes | Canonical Huffman code length for each token `0..256` (`0` = unused) |
| `265` | variable | Canonical-code bitstream, MSB-first, zero-padded on final byte |

### 2.5 Failure Modes & Edge Cases

- **Empty block:** `bwt_encode(b"")` returns `(b"", 0)`. `compress(b"")` emits `primary_index = 0`, `token_count = 0`, 257 zero-length bytes, and an empty bitstream; `decompress` verifies all three empty-stream invariants (non-zero `primary`, non-zero lengths, or trailing bytes raise `ValueError`).
- **Out-of-range indices & tokens:** `bwt_decode` raises `ValueError` if `primary_index` is outside `0..len(last_column)-1` (or `!= 0` for empty input). `mtf_decode` and `rle_encode` reject MTF indices outside `0..255`; `rle_decode` rejects tokens outside `0..256` and guards against excessive run lengths/exponents (`> 2^24`).
- **Corrupt Huffman headers & bitstreams:** `decompress` raises `ValueError` on truncated headers (`< 265` bytes), missing code lengths for non-empty streams, oversubscribed Kraft sums, truncated bitstreams, or invalid codewords exceeding `max_len`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 17-04
```

Open `work/17-04/bwt.py` and implement in pure Python stdlib:

1. **BWT** — `bwt_encode(data) -> (last_column, primary_index)` and `bwt_decode(last_column, primary_index) -> bytes` via $O(N)$ LF-mapping.
2. **MTF** — `mtf_encode(data) -> list[int]` and `mtf_decode(indices) -> bytes` over the initial alphabet `0..255`.
3. **Zero-run RLE** — `rle_encode(indices) -> list[int]` and `rle_decode(tokens) -> list[int]` using `0` (`RUNA`), `1` (`RUNB`), and `v + 1` (`2..256`) for non-zero indices.
4. **Full mini-bzip2 pipeline** — `compress(data) -> bytes` and `decompress(blob) -> bytes` matching the wire-format table in §2.4 and validating all error cases in §2.5.

Run the automated test suite:

```bash
./learn test 17-04
```

---

## 4. Further Reading

- M. Burrows & D. J. Wheeler, "A Block-sorting Lossless Data Compression Algorithm" (DEC SRC Research Report 124, 1994) — the original rotation-sorting, MTF, and LF-inversion construction.
- C. E. Shannon, "A Mathematical Theory of Communication" (1948), distilled in [`papers/shannon-information-theory.md`](../../../papers/shannon-information-theory.md) — context conditioning vs. order-0 entropy.
- J. Seward, *bzip2 and libbzip2* documentation — the production pipeline (`RUNA`/`RUNB` digits, multiple Huffman tables per 50-token group) this lesson distills.
- P. Ferragina & G. Manzini, "Opportunistic Data Structures with Applications" (FOCS 2000) — the FM-index, showing how BWT + LF-mapping powers fast compressed substring search.
