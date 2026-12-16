# Hints for 12-02: Zero-Copy I/O, `mmap` & Streaming Binary Parsers

## Level 1 — Lifetime Borrowing and Framing Invariants
A zero-copy parser never copies payload bytes into a `Vec<u8>`; instead, `Cursor<'a>` holds `data: &'a [u8]` and `offset: usize`, and each parsed `Record<'a>` slices `&self.data[payload_start..end]` with the same `'a` lifetime as the backing buffer. Every record begins with a 5-byte little-endian header: 1 byte `kind` followed by 4 bytes `len: u32` (`u32::from_le_bytes`). Check `offset >= data.len()` first for clean exhaustion, then validate `HEADER_LEN`, `MAX_PAYLOAD`, checked index arithmetic, and payload availability before advancing `offset`.

## Level 2 — Error Ordering, Cursor Stability, and Zero-Alloc Counting
Keep a shared read-only helper `inspect_next(&self) -> Result<Option<(u8, usize, usize)>, ParseError>` on `Cursor<'a>` that returns `(kind, payload_start, end)` without mutating `self.offset`. That guarantees `next_record`, `skip_record`, and `peek_kind` enforce identical validation rules and never corrupt `offset` when returning an `Err`. Check `raw_len > MAX_PAYLOAD` before checking payload truncation so an invalid 2 GiB header immediately produces `PayloadTooLarge` instead of `TruncatedPayload`. Implement `count_records`, `sum_payload_len`, and `find_kind` directly on `Cursor` without building a `Vec<Record>`, so their hot paths perform zero heap allocations.

## Level 3 — Scatter-Gather Scanning Across Slice Boundaries
For `count_parts` and `scan_parts`, avoid concatenating `parts` into a `Vec<u8>` (which would fail the zero-allocation check). Instead, track `(part_idx, byte_idx, global_offset)` in a stack struct:
```text
1. normalize(): advance part_idx (resetting byte_idx = 0) while byte_idx >= parts[part_idx].len()
2. Record start position (start_part, start_in_part, start_global) AFTER normalize()
3. Fill a stack `[u8; 5]` header loop-wise across parts; if parts end early -> TruncatedHeader
4. Validate `raw_len <= MAX_PAYLOAD` and checked addition for `LengthOverflow`
5. Skip `payload_len` bytes across parts; if parts end early -> TruncatedPayload
```
Notice that normalizing before recording `(start_part, start_in_part)` ensures empty `&[]` slices never get reported as a record's starting part, and `global_offset` matches single-slice `Cursor` error offsets identically.
