# Hints for 17-02: LZ77 Sliding Window & Mini-LZ4 Compression

## Level 1 — Anchors, Hash Chains, and Overlapping Copies

Think of the encoder as one moving `anchor`: everything before it is already emitted,
everything from `anchor` to the current position is pending literals. At each position
look up the 4-byte sequence in a hash table whose values are linked lists (`prev`
array) of earlier positions with the same 4 bytes, newest first — exactly the
hash-table chaining idea from 01-02, except the buckets hold positions. Probe at most
`max_chain` candidates inside the window, extend each candidate match byte-by-byte
against the *original data* (this naturally allows matches longer than their offset,
the overlapping-copy case), and if the best match reaches `min_match`, flush the
pending literals plus that match and jump `pos` past it (inserting every skipped
position into the chains); otherwise insert `pos` and advance by one.

## Level 2 — Length Extensions and the Final Sequence

Both length fields cap at 15 in the token nibble. Larger lengths are written as a
chain of extension bytes: emit `255`s while the remaining length is at least 255,
then one final byte with the remainder. Literal-length extensions go immediately
after the token byte; match-length extensions go *after* the 2-byte offset, because
the decoder reads literals, then decides from remaining input whether an offset
exists, then reads match extensions. The last sequence is literals-only (low nibble
0) with no offset — that is also how empty input becomes the single byte `0x00`.
Keep match length at least 4 (`length - 4` must fit the nibble arithmetic) and cap
matches at `max_match` so one runaway match cannot swallow the whole input.

### Decoder validation checklist

- Empty blob, truncated extension/literals/offset/match-extension: `ValueError`
- `offset == 0` or `offset > len(output)`: `ValueError`
- Copy matches one byte at a time from `output[-offset]` — never slice-copy a match
  longer than the offset in one shot, or overlapping runs decode incorrectly

## Level 3 — Concrete Encoder Loop

```python
heads: dict[bytes, int] = {}
prev = [-1] * len(data)
def insert(p):                      # only when data[p:p+4] exists
    seq = data[p:p+4]
    prev[p] = heads.get(seq, -1)
    heads[seq] = p

pos = anchor = 0
while pos + 4 <= len(data):
    cand, best_len, best_off, probes = heads.get(data[pos:pos+4], -1), 0, 0, 0
    while cand != -1 and pos - cand <= window_size and probes < max_chain:
        length = 4
        while pos + length < len(data) and length < max_match \
                and data[cand + length] == data[pos + length]:
            length += 1              # cand+length may pass pos: overlap is fine
        if length > best_len: best_len, best_off = length, pos - cand
        cand, probes = prev[cand], probes + 1
    if best_len >= min_match:
        tokens.append(Token(data[anchor:pos], best_off, best_len))
        for p in range(pos, min(pos + best_len, len(data) - 3)):
            insert(p)
        pos += best_len; anchor = pos
    else:
        insert(pos); pos += 1
if len(data) > 0 and (anchor < len(data) or not tokens or tokens[-1].match_length != 0):
    tokens.append(Token(data[anchor:], 0, 0))
```

Pitfall: when checking `data[cand + length]` against `data[pos + length]`, do not
stop the extension at `cand + length == pos` — the match is allowed to run past its
own start because decoding replicates bytes from the output being built.
