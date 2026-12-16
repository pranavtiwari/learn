# Hints for 02-05: Packfiles, Delta Compression & Three-Way Merge Engine

## Level 1 — Copies and Inserts, Fanout Buckets, Edit Clusters

Delta encoding is a tiny bytecode: opcode `< 128` and non-zero means "insert the
next that many literal bytes"; opcode with the `0x80` bit set means "copy", where
bits 0–3 say which offset bytes are present (little-endian) and bits 4–6 which size
bytes are present, with size 0 meaning `0x10000`. To *create* a delta, index every
4-byte sequence of the base to its positions (17-02's hash table again), scan the
target once, and greedily take the longest copy at each step, flushing pending
literals as inserts. The pack index fanout is just a histogram over the first oid
byte made cumulative — `fanout[i]` counts oids with first byte `<= i` — which turns
lookup into "binary search inside one bucket" instead of a full scan.

## Level 2 — Merge Clustering Rules

Compute base→side edits as `(start, end, replacement)` triples from an LCS diff
(01-05); coalesce runs of deletes/inserts into single edits. Then walk both lists
with two pointers, seeding a cluster with the earliest next edit and absorbing any
edit whose start falls inside `[cluster_start, cluster_end)`. Two insertions at the
same point must cluster together even though the span is empty — that is the
`start == cluster_start == cluster_end` exception. For the cluster span, rebuild
each side's version by applying only that side's edits to `base[start:end]`;
identical rebuilds merge clean, different rebuilds conflict. Adjacent edits where
one ends exactly where the next begins stay separate clusters and apply cleanly
in order — do not use `<=` in the absorption test or you will invent conflicts.

### Validation that tests will probe

- `apply_delta`: wrong base size in header, copy past the base end, insert past
  the delta end, opcode 0, output shorter/longer than the target size field
- `read_pack` / `lookup_pack_index`: bad magic, bad checksum, truncated entries
- `merge_lines`: labels must be a 2-tuple

## Level 3 — Copy Instruction Encoding and Cluster Reconstruction

```python
def emit_copy(out, offset, size):
    while size > 0:
        chunk = min(size, 0x10000)
        opcode = 0x80
        fields = bytearray()
        off_bytes = offset.to_bytes(4, "little")
        last = max((i for i, b in enumerate(off_bytes) if b), default=-1)
        for i in range(last + 1):                # include up to highest set byte
            opcode |= 1 << i; fields.append(off_bytes[i])
        if chunk != 0x10000:                     # size 0 encodes 0x10000: no bytes
            size_bytes = chunk.to_bytes(3, "little")
            last_s = max(i for i, b in enumerate(size_bytes) if b)
            for i in range(last_s + 1):
                opcode |= 1 << (4 + i); fields.append(size_bytes[i])
        out.append(opcode); out += fields
        offset += chunk; size -= chunk
```

For cluster reconstruction, apply one side's edits inside the span with a cursor:

```python
def apply_span(base, cs, ce, edits):
    out, cur = [], cs
    for (s, e, repl) in edits:
        out += base[cur:s]; out += repl; cur = e
    out += base[cur:ce]
    return out
```

Pitfall: when both seeds start at the same base line, start the cluster with ours
and let the absorption rule pull theirs in via the strict `< cluster_end` test —
ordering the seed selection this way keeps the walk deterministic.
