# Lesson 17-01: Entropy, Information Theory & Huffman Prefix Coding

**Track:** `17-compression-info-theory` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 60 min
**Prerequisite:** 01-03

> Reference: [`papers/shannon-information-theory.md`](../../../papers/shannon-information-theory.md) — Shannon (1948) distilled.

---

## 1. Why This Matters

Every compressed file, image, and LLM token stream argues with the same lower bound:
Shannon's **entropy**. If a source emits symbols with probabilities `p`, no lossless code
can average fewer than `H = -sum(p * log2(p))` bits per symbol, and a well-built
variable-length code can get within one bit of that floor. Huffman coding (1952) is the
simplest optimal construction for a known symbol distribution: give frequent symbols
short codes, rare symbols long codes, and make the code **prefix-free** so a decoder can
read it bit-by-bit with no separators. DEFLATE/gzip, JPEG, and MP3 all contain a Huffman
stage for exactly this reason. This lesson builds that stage from scratch — entropy
accounting, Kraft's inequality, canonical codes, and MSB-first bit packing — and wires it
into a byte-level `compress` / `decompress` pair.

---

## 2. Core Mental Model

### 2.1 Entropy: the floor no code can beat

A symbol with probability `p` carries `log2(1/p)` bits of surprise. Averaged over the
source, `H = -sum(p * log2(p))` bits/symbol is the information content. Fair coin:
`H = 1` bit. Four equiprobable symbols: `H = 2` bits. One repeated symbol: `H = 0`.
A prefix code assigning length `l_i` to symbol `i` costs `sum(p_i * l_i)` bits/symbol,
and Huffman is optimal among prefix codes for that distribution — never below `H`,
always below `H + 1`. Your tests assert exactly that band on skewed data.

### 2.2 Prefix codes, Kraft, and McMillan

A code is **prefix-free** if no codeword is a prefix of another — equivalently, codewords
are leaves of a binary tree and decoding is a root-to-leaf walk. Kraft's inequality says
lengths `l_i` are realizable as a prefix code iff `sum(2**-l_i) <= 1`; a *complete* code
(every internal node has two children) saturates it at exactly `1`. Huffman trees with
two or more symbols are complete, so `kraft_sum(lengths) == 1.0` for them, while the
single-symbol special case (`{sym: 1}`, sum `0.5`) leaves half the tree unused.

```text
Huffman tree for {a:2, b:3, c:5}          canonical codes (lengths c=1, a=2, b=2)
                                          sort by (length, symbol): c, a, b
          root (10)                       c : 0      (len 1)
         /       \                        a : 10     (len 2)
      c (5)     (5)                       b : 11     (len 2)
               /   \                      --- code = prev + 1, shift left
            a (2)  b (3)                      when length grows ---
  read 0 -> c;  10 -> a;  11 -> b;  no code is a prefix of another
```

### 2.3 Huffman optimality sketch, and canonical codes

Repeatedly merge the two least-frequent nodes; their combined frequency is the parent.
This greedy merge is optimal: the two rarest symbols can always be placed as deepest
siblings in some optimal tree (exchange argument), and merging them reduces the problem
to one with one fewer symbol. Tie-breaking must be deterministic — here heap entries are
ordered by `(frequency, minimum symbol in subtree, insertion sequence)`, documented in
`build_code_lengths`.

For the wire format we serialize only the **code lengths**, not the tree. Canonical codes
reconstruct exact codewords from lengths alone: sort symbols by `(length, symbol)`, then
count upward, shifting left whenever the length increases. Decoder and encoder rebuild
identical codebooks from the same length table — smaller header, no tree pointers.

### 2.4 Bit packing and the wire format

Codes are packed **MSB-first**: the first bit written becomes the most-significant bit of
the first byte, and the final partial byte is zero-padded on the right. `compress` emits
a fixed header followed by the packed stream; `decompress` rebuilds the canonical
codebook, then decodes exactly `original_length` symbols, ignoring padding bits.

| Offset | Size | Field |
|---|---|---|
| 0 | 4 | `original_length` — u32 big-endian |
| 4 | 2 | `alphabet_size` — u16 big-endian (number of header entries) |
| 6 | `2 * alphabet_size` | per symbol ascending: `symbol` u8, `code_length` u8 |
| `6 + 2*n` | rest | canonical-code bitstream, MSB-first, zero-padded final byte |

Edge cases: empty input → header `(0, 0)` with no entries and no stream. A single
distinct symbol gets length 1 and code `0`, so its stream is one zero bit per occurrence.
Truncated headers, truncated streams, and invalid codewords raise `ValueError` in
`decompress`; running out of bits in `BitReader.read_bits` raises `EOFError`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 17-01
```

Open `work/17-01/huffman.py` and implement:

1. **Entropy & frequencies**
   - `symbol_frequencies(data: bytes) -> Counter[int]` — byte counts via `collections.Counter`.
   - `shannon_entropy_bits(data: bytes) -> float` — `-sum(p * log2(p))` over byte frequencies; `0.0` for empty data.
   - `kraft_sum(code_lengths: Mapping[int, int]) -> float` — `sum(2**-l)`.
2. **Code construction**
   - `build_code_lengths(freqs: Mapping[int, int]) -> dict[int, int]` — Huffman lengths via `heapq`, deterministic tie-breaking by `(frequency, min symbol in subtree, insertion sequence)`; `{}` for empty, `{sym: 1}` for a single symbol.
   - `canonical_codes(lengths: Mapping[int, int]) -> dict[int, tuple[int, int]]` — symbol → `(code, length)`; sort by `(length, symbol)` and assign incrementing codes, shifting left when length increases.
3. **Bit streams**
   - `BitWriter.write_bits(value, count)` — validate `count >= 0` and `0 <= value < 2**count` (`ValueError`); `bit_length` property; `to_bytes()` zero-pads the final byte without mutating state.
   - `BitReader(data)` — `read_bits(count) -> int` MSB-first, raising `EOFError` when fewer than `count` bits remain; `bits_remaining` and `bits_consumed` properties (plus `tell()` returning bits consumed).
4. **Wire format** — `compress(data) -> bytes` / `decompress(blob) -> bytes` per the table in §2.4. `decompress` bounds-checks every read and raises `ValueError` on truncation or invalid codewords; trailing padding bits are ignored.

Run the automated test suite:

```bash
./learn test 17-01
```

---

## 4. Further Reading

- C. E. Shannon, "A Mathematical Theory of Communication" (1948) — entropy, source coding theorem, channel capacity. Distilled in [`papers/shannon-information-theory.md`](../../../papers/shannon-information-theory.md).
- D. A. Huffman, "A Method for the Construction of Minimum-Redundancy Codes" (1952) — the original greedy tree construction.
- T. M. Cover & J. A. Thomas, *Elements of Information Theory*, Chapters 5–6 — Kraft–McMillan, optimal alphabets, Huffman optimality proof.
- RFC 1951 (DEFLATE) — canonical Huffman codes in production: dynamic tables transmit code lengths only, exactly as this lesson's wire format does.
