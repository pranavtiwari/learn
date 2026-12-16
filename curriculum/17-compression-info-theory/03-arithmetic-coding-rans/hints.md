# Hints for 17-03: Arithmetic Coding & Asymmetric Numeral Systems (rANS)

## Level 1 — Subdivide, Rescale, Emit the Certain Bit

Arithmetic coding is one interval `[low, high)` over 32 bits. For each symbol,
`range = high - low + 1` and the symbol's slice is
`[low + range*cum_start/total, low + range*cum_end/total)`. After narrowing, while
the interval sits entirely in `[0, HALF)` emit `0`, entirely in `[HALF, TOP)` emit
`1` and subtract `HALF`, or straddles the middle (`low >= QTR and high < 3*QTR`)
count a *pending* bit and subtract `QTR` — then double the interval. Pending bits
are resolved later: every emitted bit is followed by `pending` copies of its
complement. Finish by flushing one final bit for the side `low` falls on, plus any
pending complements. For rANS, think of the state as a stack of "probability
digits": encoding pushes a symbol (state grows), and whenever the state would
overflow the symbol's slot range, spill low bytes to the output first.

## Level 2 — Normalizing Frequencies and the rANS Threshold

`normalize_frequencies` must return integers summing to exactly `total` (a power of
two, default 4096), with every present symbol ≥ 1: start from
`floor(count * total / sum)`, bump zeros to 1, then hand the leftover slots to the
largest remainders (tie-break deterministically), and if the bumps overshoot,
decrement the largest entries that stay > 1. For rANS renormalization use the
threshold `x_max = ((L << 8) // total) * f_s` for symbol `s` with frequency `f_s`:
while `x >= x_max`, emit `x & 0xFF` and shift right 8. Encoding walks the data in
reverse; collect emitted bytes in a list and **reverse the whole list** behind the
4-byte little-endian state — the decoder then consumes them in forward order.
Decoding mirrors: read the slot `x & (total-1)`, find its symbol via the cumulative
table, rebuild `x = f_s * (x >> prob_bits) + slot - cum_s`, then refill bytes
(`x = (x << 8) | next_byte`) while `x < L` (including after the final symbol, then verify `x == L` and all bytes were consumed).

### Decoder invariants to keep in sync

- Encoder and decoder must build identical cumulative tables from the same
  `freqs` (sort symbols, skip zero counts)
- Arithmetic decoder scales the stream value with
  `cum = ((value - low + 1) * total - 1) // range` and applies the same E1/E2/E3
  adjustments to `low`, `high`, *and* `value`

## Level 3 — Skeleton of Both Coders

```python
TOP, HALF, QTR = 1 << 32, 1 << 31, 1 << 30
low, high, pending = 0, TOP - 1, 0
for sym in data:                                   # arithmetic encode
    rng = high - low + 1
    high = low + (rng * cum_end[sym]) // total - 1
    low = low + (rng * cum_start[sym]) // total
    while True:
        if high < HALF: emit(0)
        elif low >= HALF: emit(1); low -= HALF; high -= HALF
        elif low >= QTR and high < 3 * QTR: pending += 1; low -= QTR; high -= QTR
        else: break
        low = (low << 1) & 0xFFFFFFFF; high = ((high << 1) | 1) & 0xFFFFFFFF
pending += 1
emit(0 if low < QTR else 1)                        # termination flush
```

```python
x = RANS_L                                         # rANS encode, reversed data
for sym in reversed(data):
    f = freqs_n[sym]
    while x >= ((RANS_L << 8) // total) * f:
        emitted.append(x & 0xFF); x >>= 8
    x = ((x // f) << prob_bits) + (x % f) + cum_start[sym]
```

Pitfall: rANS encode uses division/modulo (`x // f`, `x % f`); decode uses the slot
low bits. Mixing the two formulas up is the classic bug — verify with a two-symbol
alphabet before testing on real data.
