# Hints for 17-04: Burrows-Wheeler Transform (BWT), Move-to-Front & Block Sorting (Mini bzip2)

## Level 1 — Rotations Forward, LF-Mapping Backward

Forward BWT is conceptually trivial: build all `n` rotations, sort them, take the
last byte of each row, and remember which row is the original (`primary_index`).
Sorting rotations naively is O(n^2 log n) — fine for this lesson's block sizes.
Inversion never materializes the matrix: sort the last column `L` to get the first
column `F`, compute for each position its occurrence rank among equal bytes in `L`,
and map `LF[i] = start_of(L[i])_in_F + rank[i]`. The sort's stability guarantees the
i-th occurrence in `L` is the same byte as the i-th occurrence in `F`, which is the
whole correctness argument. Start at `primary_index`, apply LF repeatedly, and emit
`L[current]` each step to rebuild the block backwards.

## Level 2 — MTF Lists and Bijective Zero Runs

MTF is a 256-element list: find the byte's index (output it), pop it, reinsert at
front. `list.index` is O(256) per byte — acceptable here; production uses linked
structures. For zero runs, RUNA (`0`) contributes `1 * 2^k` and RUNB (`1`)
contributes `2 * 2^k` at digit `k`: encoding `z` repeatedly takes `z mod 2` —
odd emits RUNA and sets `z = (z-1)//2`, even emits RUNB and sets `z = (z-2)//2` —
until `z` hits 0. Decoding accumulates `(token + 1) * power` with `power` doubling
per digit, flushing the run when a token `>= 2` (a literal MTF index `token - 1`)
or the stream ends. Non-zero indices shift by +1 so they never collide with RUNA/RUNB.

### Huffman plumbing reused from 17-01

Build code lengths over the 257-token alphabet with the same deterministic heap
tie-breaking, serialize lengths only (257 bytes), and pack canonical codes
MSB-first. A single distinct token gets length 1 with code `0`. The decoder reads
exactly `rle_token_count` symbols, then reverses RLE → MTF → inverse BWT.

## Level 3 — LF-Mapping Construction

```python
def bwt_decode(last: bytes, primary: int) -> bytes:
    n = len(last)
    if n == 0:
        if primary != 0: raise ValueError(...)
        return b""
    if not 0 <= primary < n: raise ValueError(...)
    starts, seen = {}, {}
    for i, b in enumerate(sorted(last)):          # first column F starts
        starts.setdefault(b, i)
    lf = []
    for b in last:                                 # occurrence rank in L
        rank = seen.get(b, 0); seen[b] = rank + 1
        lf.append(starts[b] + rank)
    out = bytearray(n); idx = primary
    for k in range(n - 1, -1, -1):
        out[k] = last[idx]; idx = lf[idx]   # read, then step backwards
    return bytes(out)
```

Pitfall: stepping *before* reading reconstructs a rotation of the block shifted
by one position — if your decode is a rotation of the input, swap the two lines.
Verify on `b"banana" -> (b"nnbaaa", 3)`
and `b"mississippi" -> (b"pssmipissii", 4)` before wiring the full pipeline.
