# Lesson 17-03: Arithmetic Coding & Asymmetric Numeral Systems (rANS)

**Track:** `17-compression-info-theory` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min
**Prerequisite:** 17-01

> Reference: 17-01 built Huffman codes, where every symbol costs a whole number of bits — a 90/10 skewed source wastes almost a bit per symbol. This lesson removes the rounding.

---

## 1. Why This Matters

Huffman assigns integer-length codewords, so a symbol with probability `0.9` still costs 1 bit instead of its ideal `log2(1/0.9) ≈ 0.15` bits. On highly skewed streams (sparse telemetry, sparse bitmaps, quantized model weights) that waste dominates. **Arithmetic coding** (1979) encodes the *entire message* as one fractional interval: each symbol subdivides the interval proportionally to its probability, so the whole stream costs about `-sum(log2(p))` bits *in total*, rounding once at the end. **rANS** (2013) reaches the same entropy limit with a single integer state and LIFO stack semantics, which is why modern codecs (Zstandard's FSE/rANS family, JPEG XL's ANS, Draco) use it on the hot path.

---

## 2. Core Mental Model

### 2.1 Intervals instead of codewords

Symbols sorted by value get cumulative frequencies. The coder keeps `[low, high)` inside `[0, 2^32)`:

```text
freqs {a:1, b:3}  total=4          interval [0, 256) example:
  a -> cum [0,1)  (p=0.25)           start        [0,256)
  b -> cum [1,4]  (p=0.75)           after 'b'    [64,256)   width *= 0.75
                                     after 'a'    [64,112)   width *= 0.25
```

Each symbol shrinks the interval multiplicatively; the final stream is any number in it — hence *fractional* bits per symbol, amortized across the message. Renormalization keeps the interval wide: whenever it collapses into the top or bottom half (`E1`), or straddles the middle (`E3`, pending-bits), emit the known top bit and rescale by 2.

### 2.2 rANS: one state, stack order

rANS carries a single integer state `x >= L` (`L = 2^23`). Encoding a symbol pushes information onto a stack:

```text
x' = ((x // f_s) << prob_bits) + (x % f_s) + cum_s
```

with renormalization first: while `x` is too large for the symbol's frequency, emit its low byte (`x & 0xFF`, `x >>= 8`). Encoding runs **backwards** over the data; decoding is the mirror image forwards (`x = f_s * (x >> prob_bits) + (x & (2^prob_bits - 1)) - cum_s`). Probabilities are quantized to sum to `2^12 = 4096` (`normalize_frequencies`), every present symbol getting at least 1 slot so no symbol is unencodable.

Wire format for this lesson: 4-byte little-endian final state, then the emitted renormalization bytes **reversed** (they were produced in reverse symbol order, so reversing the byte stack makes the forward decoder consume them in the right order). An empty message encodes as just the 4-byte state `L`.

### 2.3 Frequency models

Both coders take a raw count table `freqs: Mapping[int, int]` (byte value → count). Symbols with count `0` are excluded; a data symbol missing from the table raises `ValueError`. The decoder must be given the *same* table — in production it travels in the file header (like 17-01's Huffman lengths).

**Edge cases:** empty data → `arithmetic_encode` returns `b""`, `rans_encode` returns the 4-byte initial state. `arithmetic_decode`/`rans_decode` with `length == 0` return `b""`. Truncated rANS streams raise `ValueError`. `normalize_frequencies` raises `ValueError` for negative counts, non-positive or non-power-of-two totals, or fewer slots than present symbols.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 17-03
```

Open `work/17-03/entropy_coding.py` and implement:

1. **Models** — `normalize_frequencies(counts, total=4096)` (largest-remainder scaling, present symbols ≥ 1, exact sum `total`); `cumulative_frequencies(freqs)` (symbol → interval start, sorted order); `ideal_length_bits(data, freqs)` (`-Σ log2 p` over occurrences).
2. **Arithmetic coding** — `arithmetic_encode(data, freqs) -> bytes` with 32-bit Witten–Neal–Cleary renormalization (E1/E2/E3 + pending bits, MSB-first packing); `arithmetic_decode(blob, freqs, length) -> bytes`.
3. **rANS** — `rans_encode(data, freqs) -> bytes` and `rans_decode(blob, freqs, length) -> bytes` per §2.2, renormalizing in whole bytes.

Run the automated test suite:

```bash
./learn test 17-03
```

---

## 4. Further Reading

- I. H. Witten, R. M. Neal & J. G. Cleary, "Arithmetic Coding for Data Compression" (1987) — the E1/E2/E3 finite-precision construction used here.
- R. Neal, "A probabilistic interpretation of arithmetic coding" — the interval view behind §2.1.
- J. Duda, "Asymmetric numeral systems: entropy coding combining speed of Huffman with compression of arithmetic coding" (2013) — the rANS/tANS origin; Zstandard's FSE is its finite-state sibling.
- J. Duda, K. Tahboub & J. S. Patel, "rANS++" blog posts — renormalization thresholds and byte-output ordering in practice.
