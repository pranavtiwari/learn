# Lesson 02-05: Packfiles, Delta Compression & Three-Way Merge Engine

**Track:** `02-version-control` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min
**Prerequisite:** 02-01, 01-05

> Reference: 02-01 built Git's loose object store (zlib blobs under SHA-1 names). Production repositories instead store objects in *packfiles* — and merging branches needs a real three-way merge.

---

## 1. Why This Matters

Loose objects under `.git/objects/xx/yy...` are clean for learning, but they collapse at repository scale. If a 50 KB source file changes by three lines across 10,000 commits, storing 10,000 independent blobs wastes 500 MB of disk and thousands of filesystem inodes—and cloning over the network would transfer the entire redundant history.

During `git gc` and `git push`, Git packs objects into a single binary `.pack` stream using **delta compression** (encoding an object as tiny copy/insert instructions against a similar base object, often shrinking storage by 10×–100×) alongside a `.idx` **fanout index** so any object can be located in microseconds without scanning the pack linearly. On the workflow side, combining parallel branches requires a **three-way merge**: comparing both `ours` and `theirs` against their common ancestor (`base`) distinguishes who changed what, automatically integrating disjoint or identical edits while isolating overlapping edits into conflict markers.

This lesson builds a complete packfile + delta + fanout + three-way merge engine in Python. The pack format is a simplified, uncompressed cousin of Git's real `.pack`/`.idx` so every byte offset is directly inspectable, while the binary delta opcodes and merge semantics match Git's design.

---

## 2. Core Mental Model

### 2.1 Git Binary Delta Encoding & Rolling Matches

A delta transforms `base` bytes into `target` bytes using an unsigned LEB128 varint header (`base_size`, then `target_size`) followed by two opcode kinds:

| Opcode Byte | Kind | Encoding | Semantics |
|---|---|---|---|
| `0x00` | Invalid | — | Must raise `ValueError` |
| `0x01..0x7F` | **Insert** | `opcode` literal bytes follow | Append those `opcode` bytes (max 127 per instruction) |
| `0x80..0xFF` | **Copy** | Bitmask `opcode & 0x7F`: bits 0–3 select `offset` bytes (LE), bits 4–6 select `size` bytes (LE) | Copy `size` bytes from `base[offset : offset + size]`; if encoded `size == 0`, actual size is `0x10000` (65,536 bytes!) |

**Worked trace:** Transform `base = b"hello world"` (11 bytes) into `target = b"hello!"` (6 bytes):

```text
Header: 0x0b (base_size=11) | 0x06 (target_size=6)
Op 1:   0x90 0x05            -> 0x80 | 0x10 (copy bit + size_byte_0 flag, offset=0 implicit), size=5
                             -> copies base[0:5] = b"hello"
Op 2:   0x01 0x21            -> insert 1 byte: 0x21 ('!') -> appends b"!"
Result: b"hello!" (matches target_size=6)
```

Notice the 64 KiB copy limit: because `size == 0` encodes `0x10000` (65,536) and 3 bytes max can represent up to `0xFFFFFF`, large matches in `create_delta` must never exceed `0x10000` per copy instruction (chunking a 70,000-byte match into a 65,536-byte copy + a 4,464-byte copy). To find matches efficiently in $O(N)$ time, `create_delta` indexes 4-byte fingerprints from `base` in a hash table, greedily extends matches $\ge 4$ bytes, and flushes unmatched spans as $\le 127$-byte inserts.

### 2.2 Packfiles & 256-Bucket Fanout Index

This lesson's simplified packfile frames objects sequentially without zlib wrappers so offsets stay transparent:

```text
+--------+-------------+------------+-----------------------------------+------------------+
| "PACK" | version = 2 | count      | entry_0, entry_1, ..., entry_n-1  | SHA-1 trailer    |
| 4 B    | u32BE (4 B) | u32BE (4B) | type u8 | uvarint size | raw data | 20 B             |
+--------+-------------+------------+-----------------------------------+------------------+
```

Object IDs follow Git's exact formula: `sha1(f"{type_name} {len(data)}\x00".encode() + data).digest()` (20 raw bytes), where `type` is `1=commit`, `2=tree`, `3=blob`, `4=tag`.

Scanning `n` variable-length entries linearly is $O(n)$. The `.idx` index makes lookup $O(\log(n / 256))$:

| Section | Size | Layout |
|---|---|---|
| Fanout table | `256 * 4 = 1024 B` | `fanout[i]` (`u32BE`) = count of objects whose `oid[0] <= i` (`fanout[255] == count`) |
| Sorted entries | `count * 24 B` | Sorted by `oid`: `20-byte oid` + `u32BE pack_offset` |
| Pack checksum | `20 B` | Trailing SHA-1 copied from the `.pack` file |
| Index checksum | `20 B` | SHA-1 over all preceding index bytes |

On `lookup_pack_index(index, oid)`, the reader checks `oid[0]` to slice `[lo, hi)` directly (`lo = 0 if b0 == 0 else fanout[b0 - 1]`, `hi = fanout[b0]`) and binary-searches only that tiny bucket.

### 2.3 Three-Way Line Merge & Edit Clustering

A two-way diff between `ours` and `theirs` cannot tell whether `ours` added a line or `theirs` deleted it. Introducing the common ancestor `base` resolves intent:

1. Compute minimal edit scripts `base -> ours` and `base -> theirs` (via deterministic DP / LCS) as half-open base spans `(base_start, base_end, replacement_lines)`.
2. Walk both edit lists together in ascending `base_start` order, grouping edits into a **cluster** whenever an edit overlaps the current cluster's `[c_start, c_end)` span (`edit.start < c_end`, or `edit.start == c_end` when `c_start == c_end` for same-point insertions).
3. Emit each cluster:
   - Unmodified gaps between clusters copy directly from `base`.
   - Only one side touched the cluster → apply that side's lines cleanly.
   - Both sides produced **identical** replacement lines → deduplicate and apply once cleanly.
   - Both sides produced **different** replacement lines → emit a conflict hunk and increment `conflicts`:

```text
<<<<<<< ours
(ours' version of the cluster span)
=======
(theirs' version of the cluster span)
>>>>>>> theirs
```

**Worked cascading trace:** Suppose `base = ["a", "b", "c", "d", "e"]`, `ours = ["A", "b", "C", "d", "e"]` (two separate edits at line `0` and line `2`), and `theirs = ["X", "Y", "Z", "d", "e"]` (one edit spanning `0..3`). Because `theirs`'s span `[0, 3)` overlaps both of `ours`'s edits, all three merge into **one** cluster `[0, 3)`, yielding a single clean conflict block over `["A", "b", "C"]` vs. `["X", "Y", "Z"]`, followed by clean `"d", "e"`. Adjacent edits at `0..1` and `1..2` (touching at boundary `1` with `c_start < c_end`) do **not** overlap and merge cleanly!

### Failure Modes & Edge Cases

- **Hostile delta inputs:** `apply_delta` must raise `ValueError` on empty deltas, mismatched `base_size`, truncated or >10-byte varints, `opcode == 0`, truncated offset/size/literal bytes, out-of-bounds copies (`offset + size > len(base)`), target output overflowing `target_size`, underflow (`len(out) != target_size`), or trailing unconsumed bytes.
- **Corrupt pack or index:** `read_pack` / `object_offsets` / `build_pack_index` must verify `b"PACK"`, version `2`, object count bounds, valid object types (`1..4`), and the 20-byte SHA-1 trailer. `lookup_pack_index` must verify index checksum, `len(oid) == 20`, and monotonic non-decreasing `fanout` values (`fanout[i] <= fanout[i+1]`).
- **Merge edge cases:** Delete-vs-modify on the same base line is a conflict; identical insertions at the same point merge cleanly, while different insertions at the same point conflict; invalid `labels` (`len(labels) != 2`) must raise `ValueError`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 02-05
```

Open `work/02-05/packfile.py` and implement:

1. **Deltas:** `create_delta(base: bytes, target: bytes) -> bytes` (using 4-byte matching and chunking copies at `0x10000`) and `apply_delta(base: bytes, delta: bytes) -> bytes` (strictly validated).
2. **Packfile:** `object_id(obj_type: int, data: bytes) -> bytes` (validating type `1..4`), `write_pack(objects: Sequence[tuple[int, bytes]]) -> bytes`, `read_pack(data: bytes) -> list[tuple[int, bytes]]`, and `object_offsets(pack: bytes) -> list[int]`.
3. **Fanout index:** `build_pack_index(pack: bytes) -> bytes` and `lookup_pack_index(index: bytes, oid: bytes) -> int | None`.
4. **Three-way merge:** `merge_lines(base, ours, theirs, labels=("ours", "theirs")) -> MergeResult` (using the provided `MergeResult(lines, conflicts)` dataclass) and `merge_text(base, ours, theirs, labels=("ours", "theirs")) -> tuple[str, int]`.

Run the automated test suite:

```bash
./learn test 02-05
```

---

## 4. Further Reading

- [`../../../papers/myers-diff.md`](../../../papers/myers-diff.md) — Eugene Myers's $O(ND)$ diff algorithm used to generate minimal edit scripts for three-way merges.
- Git Technical Documentation, `Documentation/technical/pack-format.txt` — the production `.pack` v2 and `.idx` v2 binary formats (including `OFS_DELTA` and `REF_DELTA`).
- Git Documentation, *Delta compression in Git* — sliding-window object sorting and delta-chain depth limits.
- Sanjeev Khanna, Keshav Kunal & Benjamin C. Pierce, *A Formal Investigation of Diff3* (FSTTCS, 2007) — why three-way merge clusters overlapping edits and where sync regions can diverge.
