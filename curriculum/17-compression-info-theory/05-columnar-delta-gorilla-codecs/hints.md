# Hints for 17-05: Specialized Columnar & Delta Codecs (Varint, ZigZag, Gorilla Float & Frame-of-Reference)

## Level 1 — Seven Bits at a Time, Differences First

LEB128 is a loop: emit `v & 0x7F` with the high bit set while `v >= 128`, shifting
right 7 each time; the final byte clears the continuation bit. Decoding reverses
it and reports the next offset so callers can chain fields in a header. Zigzag maps
signed to unsigned as `(v << 1) ^ (v >> 63)` for 64-bit values (or equivalently
`2*v` for `v >= 0`, `-2*v - 1` for `v < 0`); decode with `(zz >> 1) ^ -(zz & 1)`.
Delta-of-delta is two passes of differencing with the convention
`[first, first_diff, diff_of_diffs...]` — write the decode as two prefix-sum passes
and test the empty/singleton cases by hand first.

## Level 2 — Bit Packing and the Gorilla Window

FOR packing is a bit accumulator: keep `(acc, nbits)`; for each offset do
`acc |= offset << nbits; nbits += width`, spilling whole bytes from the bottom
while `nbits >= 8`. Decode mirrors it by refilling the accumulator from the byte
stream. For Gorilla you need three helpers over a 64-bit pattern: leading zeros
(`64 - xor.bit_length()`), trailing zeros (index of the lowest set bit, via
`(xor & -xor).bit_length() - 1`), and the meaningful bits (`xor >> trailing`,
`64 - leading - trailing` wide). The reuse branch pays off only when a new XOR's
window fits inside the previous one — track `(prev_leading, prev_trailing)`
exactly as the decoder will reconstruct them, including the 5-bit clamp of
leading zeros at 31 (clamping widens the meaningful field, never loses bits).

### Signed range discipline

Restrict `encode_svarint` to `[-(2**63), 2**63 - 1]` and `encode_uvarint` to
`[0, 2**64)`; raise `ValueError` outside. FOR headers store the base as a signed
varint, so column values must fit the same range.

## Level 3 — Gorilla Encode/Decode Skeleton

```python
def gorilla_encode(values):
    out = bytearray(encode_uvarint(len(values)))
    if not values: return bytes(out)
    bits = _BitWriter()
    prev = struct.unpack(">Q", struct.pack(">d", values[0]))[0]
    bits.write_bits(prev, 64)
    prev_lead = prev_trail = None
    for v in values[1:]:
        cur = struct.unpack(">Q", struct.pack(">d", v))[0]
        xor = prev ^ cur
        if xor == 0:
            bits.write_bits(0, 1)
        else:
            lead = 64 - xor.bit_length()
            trail = (xor & -xor).bit_length() - 1
            bits.write_bits(1, 1)
            if prev_lead is not None and lead >= prev_lead and trail >= prev_trail:
                bits.write_bits(0, 1)
                width = 64 - prev_lead - prev_trail
                bits.write_bits(xor >> prev_trail, width)
            else:
                bits.write_bits(1, 1)
                lead_c = min(lead, 31)
                bits.write_bits(lead_c, 5)
                bits.write_bits((64 - lead_c - trail) - 1, 6)
                bits.write_bits(xor >> trail, 64 - lead_c - trail)
                prev_lead, prev_trail = lead_c, trail
        prev = cur
    return bytes(out) + bits.to_bytes()
```

Pitfall: the meaningful-bit count is written as `count - 1` in 6 bits, so a count
of 64 needs the field value 63 — and when the leading count clamps at 31, recompute
the meaningful width from the *clamped* leading value on both sides.
