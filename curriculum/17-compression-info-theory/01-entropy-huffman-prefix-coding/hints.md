# Hints for 17-01: Entropy, Information Theory & Huffman Prefix Coding

## Level 1 — Entropy Is Counting, Lengths Are a Tree

Everything starts from the byte histogram: `Counter(data)` gives frequencies, and
entropy is `-sum((c/n) * log2(c/n))` over those counts (empty input is `0.0`, not a
division by zero). Huffman lengths come from a binary tree built with a `heapq`
min-heap (your 01-03 prerequisite): repeatedly pop the two smallest-frequency nodes,
merge them under a parent whose frequency is their sum, and push the parent back.
The depth of each leaf in the final tree is that symbol's code length.
Single-symbol input is the degenerate tree: assign length 1 by fiat so the code
stream still carries one bit per occurrence.

## Level 2 — Deterministic Merges and Canonical Codes

Never let `heapq` compare your tree nodes directly. Order heap entries by
`(frequency, minimum symbol in the subtree, insertion sequence)` — subtrees have
disjoint leaf sets, so minimum symbols are distinct and the order is total and
reproducible. For canonical codes, sort symbols by `(length, symbol)`, then walk
the list counting upward: `code += 1` for each next symbol, and `code <<= delta`
whenever the length grows from the previous symbol. The first code of the shortest
length is all zeros. `Kraft` check: a complete tree with >= 2 symbols satisfies
`sum(2**-l) == 1.0`; use that as a quick self-test while debugging merges.

### Bit packing MSB-first

Keep a small pending accumulator in `BitWriter`: shift in `value`, and whenever at
least 8 bits are pending, emit the **top** byte and keep the remainder. `to_bytes`
pads the final partial byte with zeros on the right (shift left). `BitReader` is
the mirror: hand out bits from the most-significant side of each byte, and raise
`EOFError` *before* consuming anything if `count > bits_remaining`.

## Level 3 — Wire Format and Decode Loop Pitfalls

Header layout (all big-endian): `struct.pack(">IH", len(data), len(lengths))`, then
`bytes((symbol, length))` for each symbol in ascending order — lengths and
symbols are both single bytes. `decompress` must bounds-check: fewer than 6 bytes,
fewer than `2 * alphabet_size` entry bytes, or a stream that ends mid-symbol are
all `ValueError` (wrap the reader's `EOFError`). Decode by accumulating one bit at
a time into `(code, length)` until it matches the reverse canonical map; exceeding
the maximum code length means the stream is corrupt — raise `ValueError` rather
than looping forever on padding bits. Stop after exactly `original_length`
symbols and ignore whatever bits remain in the final byte.

```python
lengths = build_code_lengths(symbol_frequencies(data))
codes = canonical_codes(lengths)          # symbol -> (code, length)
writer = BitWriter()
for byte in data:
    code, nbits = codes[byte]
    writer.write_bits(code, nbits)
blob = header + writer.to_bytes()
```
