# Lesson 17-03: Arithmetic Coding & Asymmetric Numeral Systems (rANS)

**Track:** `17-compression-info-theory` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min
**Prerequisite:** 17-01

> Reference: 17-01 built Huffman codes, where every symbol costs a whole number of bits — a 90/10 skewed source wastes almost a bit per symbol. This lesson removes the rounding.

---

## 1. Why This Matters

Huffman coding assigns an integer-length codeword to each symbol, imposing a 1-bit floor per symbol. For a binary telemetry stream where `0` occurs 99% of the time and `1` occurs 1%, Shannon entropy is $\approx 0.081$ bits/symbol, yet Huffman must emit at least **1 bit/symbol**—over **12x** larger than the entropy limit. On sparse bitmaps, quantized model weights, and binary context models, that rounding penalty dominates.

**Arithmetic coding** (1979/1987) breaks the 1-bit barrier by encoding the *entire message* as a single sub-interval of $[0, 1)$, paying $-\log_2(p_s)$ fractional bits per symbol and rounding once at EOF. **Range Asymmetric Numeral Systems (rANS)** (Duda, 2013) reaches the same limit with a single integer state and stack (LIFO) semantics—powering **Zstandard** (via FSE), **JPEG XL**, and **Google Draco**.

Implementing both in integer arithmetic exposes the exact invariants that keep real entropy coders sound: floating-point intervals lose precision after ~53 bits, omitting `E3` underflow rescaling deadlocks intervals straddling $0.5$, and misaligning rANS renormalization thresholds silently corrupts decoded output.

---

## 2. Core Mental Model

### 2.1 Frequency Scaling and Cumulative Models

Both coders require a validated frequency model `freqs: Mapping[int, int]` over byte symbols (`0..255`). Zero-count symbols are excluded, negative counts raise `ValueError`, and symbols are ordered ascending so encoder and decoder build identical cumulative intervals $[start_s, start_s + f_s)$.

- **Arithmetic coding** accepts any positive frequency total $T \le 2^{30}$ (`_QTR`). Dividing by `total` during interval subdivision keeps arithmetic exact inside 32-bit registers.
- **rANS** fixes `total` to a power of two (`RANS_TOTAL = 1 << 12 = 4096`) so slot lookup is a bitmask `x & 4095` and division by `total` is a right shift `>> 12`. `normalize_frequencies(counts, total=4096)` scales raw counts proportionally using largest-remainder allocation (breaking remainder ties toward smaller symbol IDs), guarantees every present symbol receives at least `1` slot (so no present symbol has zero probability), and trims the largest scaled symbols if clamping small counts to `1` overshoots `total`.

`ideal_length_bits(data, freqs)` computes $-\sum_{b \in data} \log_2(f_b / T)$—the theoretical Shannon benchmark your encoded streams should approach within a few bits of header/tail overhead.

### 2.2 Integer Arithmetic Coding & E1/E2/E3 Renormalization

Conceptually, arithmetic coding narrows an interval `[low, high]` inside `[0, 2^32 - 1]` as each symbol arrives:

```text
freqs {a:1, b:3}  total=4          conceptual [0, 256) trace:
  a -> cum [0, 1)  (p = 0.25)        start      [0, 256)    width = 256
  b -> cum [1, 4)  (p = 0.75)        encode 'b' [64, 256)   width = 192  (0.75x)
                                     encode 'a' [64, 112)   width = 48   (0.25x)
```

With finite 32-bit bounds `[low, high]` (`_TOP = 2^32`, `_HALF = 2^31`, `_QTR = 2^30`, `_THREE_QTR = 3 * 2^30`), `rng = high - low + 1` shrinks until integer truncation would collapse two distinct symbols onto the same bound. Whenever the leading bits of `low` and `high` are known—or the interval hugs the midpoint—renormalization doubles the interval width in a loop:

| Condition | Name | Action |
| :--- | :--- | :--- |
| `high < _HALF` | **E1** (bottom half) | Emit `0`, flush `pending` `1` bits; shift `low`, `high` left 1 (`high |= 1`) |
| `low >= _HALF` | **E2** (top half) | Emit `1`, flush `pending` `0` bits; subtract `_HALF`; shift `low`, `high` left 1 |
| `low >= _QTR` and `high < _THREE_QTR` | **E3** (straddles half) | Increment `pending`; subtract `_QTR`; shift `low`, `high` left 1 |

At EOF, increment `pending` by 1 and emit `0` if `low < _QTR` else `1`, resolving any lingering midpoint ambiguity, then pack bits MSB-first into bytes. Because an interval number has no built-in stop symbol, `arithmetic_decode(blob, freqs, length)` takes `length` explicitly, seeds a 32-bit `value` window from the stream (zero-padding past EOF), and mirrors every E1/E2/E3 rescale while shifting `value`.

### 2.3 Single-State rANS: LIFO Stack & Renormalization Invariant

Instead of shrinking an interval, rANS encodes symbols into a single unsigned integer state `x` maintained inside the invariant interval `[RANS_L, RANS_L << 8)` where `RANS_L = 1 << 23`:

```text
encode(x, sym):
  1. Renormalize down: while x >= ((RANS_L << 8) // RANS_TOTAL) * f_s:
       emit low byte (x & 0xFF);  x >>= 8
  2. Push symbol:
       x' = ((x // f_s) << 12) + (x % f_s) + cum_s

decode(x):
  1. slot = x & 4095   -> lookup sym with cum_s <= slot < cum_s + f_s
  2. Pop symbol:
       x = f_s * (x >> 12) + (slot - cum_s)
  3. Renormalize up: while x < RANS_L:
       x = (x << 8) | next_stream_byte
```

Notice the dual relationship: `x' = ((x // f_s) * M) + (x % f_s) + cum_s` replaces a symbol-specific base-`f_s` digit with a base-`M` (`4096`) digit, multiplying `x` by roughly $M / f_s = 1 / p_s$ and thereby adding $\log_2(1 / p_s)$ bits of information to `x`! Because each step modifies the **least-significant** end of `x` and renormalization strips/restores bytes at the same end, rANS behaves as a **LIFO stack**: the encoder processes `reversed(data)`, emits renormalization bytes, and outputs the 4-byte little-endian final state `x` followed by `bytes(reversed(emitted))`. The decoder starts from that final state, decodes symbols forwards, and must land back on `x == RANS_L` with all stream bytes consumed.

| Coder | Bits / Symbol | Processing Order | State | Hot-Path Ops | Production Examples |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Huffman (17-01)** | $H$ to $H + 1$ | Forward (FIFO) | Bit buffer + tree | Table/prefix lookup | DEFLATE, JPEG, MP3 |
| **Arithmetic** | $\approx H$ | Forward (FIFO) | `(low, high)` 2 regs | `mul` + `div` + bit E1/E2/E3 | CABAC (H.264/265), AV1 |
| **rANS** | $\approx H$ | Reverse encode / Forward decode | Single `x` (`32-bit`) | `div` (encode), `mul` + mask (decode) | Zstd (FSE/tANS), JPEG XL, Draco |

### 2.4 Failure Modes & Edge Cases

- **Empty inputs:** `arithmetic_encode(b"", freqs)` returns `b""`; `rans_encode(b"", freqs)` returns `RANS_L.to_bytes(4, "little")`. Both decoders return `b""` when `length == 0`.
- **Invalid frequency tables:** Negative counts, non-power-of-two or non-positive `total` in `normalize_frequencies`, `total < len(symbols)`, or bytes absent from `freqs` raise `ValueError`. Arithmetic coding also rejects `total > _QTR` (`2^30`).
- **Corrupt rANS streams & bounds:** `length < 0` raises `ValueError`. In `rans_decode`, blobs `< 4` bytes, EOF while refilling `x < RANS_L`, leftover bytes (`pos != len(stream)`), or `x != RANS_L` at the end all raise `ValueError`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 17-03
```

Open `work/17-03/entropy_coding.py` and implement in pure Python stdlib (using constants `RANS_PROB_BITS = 12`, `RANS_TOTAL = 1 << 12`, `RANS_L = 1 << 23`):

1. **Frequency & entropy helpers** — `normalize_frequencies(counts, total=RANS_TOTAL)`, `cumulative_frequencies(freqs)`, and `ideal_length_bits(data, freqs)`.
2. **Arithmetic coding** — `arithmetic_encode(data, freqs) -> bytes` (32-bit Witten–Neal–Cleary E1/E2/E3 + pending bits, MSB-first) and `arithmetic_decode(blob, freqs, length) -> bytes`.
3. **Byte-oriented rANS** — `rans_encode(data, freqs) -> bytes` (reverse symbol order, 4-byte LE final state + reversed emission bytes) and `rans_decode(blob, freqs, length) -> bytes` (verifying final `x == RANS_L` and full stream consumption).

Run the automated test suite:

```bash
./learn test 17-03
```

---

## 4. Further Reading

- C. E. Shannon, "A Mathematical Theory of Communication" (1948), distilled in [`papers/shannon-information-theory.md`](../../../papers/shannon-information-theory.md) — source entropy and why symbol-by-symbol prefix codes lose to block/stream coding.
- I. H. Witten, R. M. Neal & J. G. Cleary, "Arithmetic Coding for Data Compression" (*CACM* 1987) — the exact 32-bit integer E1/E2/E3 construction implemented here.
- J. Duda, "Asymmetric numeral systems: entropy coding combining speed of Huffman with compression of arithmetic coding" (2013) — the rANS/tANS foundation behind Zstandard FSE.
- F. Giesen, "Interleaved entropy coders" (2014) — how SIMD/superscalar CPUs run multiple rANS states in parallel.
