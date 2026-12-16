# Lesson 02-05: Packfiles, Delta Compression & Three-Way Merge Engine

**Track:** `02-version-control` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min
**Prerequisite:** 02-01, 01-05

> Reference: 02-01 built Git's loose object store (zlib blobs under SHA-1 names). Production repositories instead store objects in *packfiles* — and merging branches needs a real three-way merge.

---

## 1. Why This Matters

Every `git gc` on a large repository produces a packfile: hundreds of thousands of objects in one stream, most stored as **deltas** against a similar base object (a blob's previous version differs by a few lines, so storing the diff is ~100× smaller than a fresh copy). Finding an object in the pack fast needs the `.idx` fanout index. On the `merge` side, Git's default strategy is a line-level three-way merge against the common ancestor (merge-base from 02-02): edits on only one side apply cleanly, identical edits deduplicate, and overlapping edits become conflict hunks. This lesson builds all three mechanisms in a documented, simplified format inspired by Git's — byte-layout-compatible in spirit, deliberately not a real `.pack` clone (entries are stored uncompressed here so every byte is inspectable).

---

## 2. Core Mental Model

### 2.1 Delta instructions

A delta transforms a *base* into a *target* with two opcode kinds (Git's encoding):

- **Insert** (`opcode` in `1..127`): copy the next `opcode` literal bytes from the delta.
- **Copy** (`opcode & 0x80`): bits 0–3 flag which offset bytes follow, bits 4–6 flag which size bytes follow (little-endian fields); a size field of 0 means `0x10000`. Copies read from the base.
- `opcode == 0` is invalid.

Header: uvarint base size, uvarint target size (LEB128 as in 17-05), then instructions until the target is complete.

```text
base  = "hello world"
delta = 0b 06 | 90 05 | 01 21     (copy 5 @ 0, insert "!") -> "hello!"
```

`create_delta` finds matches with a 4-byte-sequence index over the base (same hash idea as 17-02), emits copies for runs ≥ 4 bytes, and inserts everything else.

### 2.2 Packfile and fanout index

```text
PACK | version u32BE=2 | count u32BE |
  per object: type u8 (1=commit 2=tree 3=blob 4=tag), uvarint size, raw data
SHA-1 (20 bytes) over all preceding bytes
```

Object ids are Git-style: `sha1("<type> <size>\x00" + data)`. The `.idx`-style index for this lesson:

| Section | Content |
|---|---|
| fanout | 256 × u32BE; `fanout[i]` = number of oids whose first byte `<= i` |
| entries | per object sorted by oid: 20-byte oid + u32BE pack offset |
| pack checksum | the pack trailer (20 bytes) |
| index checksum | SHA-1 of all preceding index bytes (20 bytes) |

Lookup uses the fanout to enter the right bucket directly, then binary-searches only that bucket.

### 2.3 Three-way merge

Diff base→ours and base→theirs into edit lists `(base_start, base_end, replacement)` — reuse your LCS diff from 01-05 (implemented here with a deterministic DP). Walk both edit lists in base order, clustering overlapping edits (an edit joins the cluster while its start is inside the cluster's base span, or it is an insertion at the same point):

- cluster touched by one side → apply it
- both sides, identical result for the span → apply once, no conflict
- both sides, different results → conflict hunk:

```text
<<<<<<< ours
(ours' version of the span)
=======
(theirs' version of the span)
>>>>>>> theirs
```

Adjacent-but-disjoint edits (one ends where the other starts) are *not* conflicts. Deleting lines the other side edited is a conflict. Two different insertions at the same point conflict; identical insertions merge cleanly.

**Edge cases:** delta application validates base/target sizes, copy bounds, truncated instructions, and trailing garbage (`ValueError`). `read_pack` verifies the SHA-1 trailer. `lookup_pack_index` verifies the index checksum and requires a 20-byte oid. `merge_lines` returns a `MergeResult(lines, conflicts)` with a `clean` property.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 02-05
```

Open `work/02-05/packfile.py` and implement:

1. **Deltas** — `create_delta(base, target) -> bytes`, `apply_delta(base, delta) -> bytes` per §2.1.
2. **Packfiles** — `object_id(obj_type, data) -> bytes` (Git-style), `write_pack(objects) -> bytes`, `read_pack(data) -> list[(type, data)]`, `object_offsets(pack) -> list[int]`.
3. **Index** — `build_pack_index(pack) -> bytes`, `lookup_pack_index(index, oid) -> int | None` per §2.2.
4. **Merge** — `merge_lines(base, ours, theirs, labels=("ours","theirs")) -> MergeResult` and `merge_text(base, ours, theirs, labels=...) -> (text, conflicts)` per §2.3.

Run the automated test suite:

```bash
./learn test 02-05
```

---

## 4. Further Reading

- Git documentation, "Pack format" (`Documentation/technical/pack-format.txt`) — the real header, type/varint entry encoding, ofs/ref deltas, and idx v2 fanout this lesson simplifies.
- Git documentation, "Delta compression in Git" — window/depth heuristics and why similar objects are chosen as bases.
- W. Bram Cohen / GNU diff3 literature — sync-region three-way merging; `git merge-file` conflict-marker conventions (`<<<<<<<`, `=======`, `>>>>>>>`).
