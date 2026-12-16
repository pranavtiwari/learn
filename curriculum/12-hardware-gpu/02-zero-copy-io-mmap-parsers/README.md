# Lesson 12-02: Zero-Copy I/O, `mmap` & Streaming Binary Parsers

**Track:** `12-hardware-gpu` | **Difficulty:** L3 (Systems Engineer) | **Language:** Rust | **Est. Time:** 90 min

> Reference: `03-01` (virtual memory & page tables), `03-04` (CPU caches & memory bandwidth); Rust Nomicon / lifetime borrowing rules.

---

## 1. Why This Matters

Conventional buffered I/O copies every byte twice before application logic ever inspects it: first from the storage controller or NIC into the kernel page cache (via DMA), and then from the kernel page cache into a user-space `Vec<u8>` via `read(2)`. A naive binary parser then allocates a fresh `Vec<u8>` per record or packet payload, turning a sequential scan into tens of thousands of `malloc`/`memcpy` calls that thrash L1/L2 caches and trigger allocator lock contention.

Memory-mapped I/O (`mmap`) and scatter-gather vectored I/O (`readv`/`writev`) eliminate those redundant copies:

1. **Page-cache residency without user copies:** `mmap` maps the kernel's page-cache frames directly into the process's virtual address space. Sequential reads fault pages in lazily on first touch (often batched via kernel readahead), and hot pages stay resident in RAM so subsequent reads run at memory speed with zero syscalls.
2. **When `mmap` helps vs. hurts:** `mmap` excels for read-mostly, random-access, or shared immutable datasets (indexes, SSTables, columnar parquet/IPC files, read-only packet captures) where the OS page cache already backs the data. It hurts when small random writes trigger page faults and dirty-page writeback stalls, when synchronous I/O errors raise `SIGBUS` instead of returning `Result`, or when a streaming workload never re-reads pages and bloats TLB/page-table state.
3. **Zero-copy lifetime borrowing (`&'a [u8]`):** Regardless of whether bytes arrive from an `mmap` region, an arena slab, or a vectored buffer slice, Rust's borrow checker lets a parser return `Record<'a> { kind, payload: &'a [u8] }` pointing directly into the backing slice. The compiler statically guarantees the backing mapping cannot be unmapped or dropped while any parsed `Record<'a>` remains alive, with zero heap allocations on the hot path.
4. **Vectored I/O framing:** Network rings and scatter-gather buffers often deliver a logical byte stream across disjoint `&[&[u8]]` slices. Reassembling them into a contiguous `Vec<u8>` destroys zero-copy efficiency; a streaming scatter-gather scanner steps across slice boundaries using only stack registers.

---

## 2. Core Mental Model

### 2.1 Binary Wire Format

Every record in the stream uses a fixed 5-byte header followed by a variable-length payload:

```text
Byte:   0        1   2   3   4        5 .. 5 + len
      +--------+--------------------+-------------------------+
      |  kind  |  len (u32, LE)     |  payload bytes          |
      |  1 B   |  4 bytes           |  len bytes              |
      +--------+--------------------+-------------------------+
      |<------ HEADER_LEN = 5 ----->|<---- <= MAX_PAYLOAD --->|

Constants:
  HEADER_LEN  = 5
  MAX_PAYLOAD = 1 << 20   (1 MiB = 1,048,576 bytes)
```

- `kind` is an opaque `u8` tag.
- `len` is an unsigned 32-bit little-endian integer (`u32::from_le_bytes` / `u32::to_le_bytes`).
- Payloads may be empty (`len == 0`), up to and including `MAX_PAYLOAD`.

### 2.2 Zero-Copy Lifetime Flow & Vectored Scanning

```text
Backing buffer (SliceSource / OwnedSource / mmap region):
  [ hdr0 | payload0 | hdr1 | payload1 | ... ]
     ^       ^
     |       +-- Record<'a>.payload borrows directly (&'a [u8]) -> 0 copies, 0 allocs
     +---------- Cursor<'a> advances `offset` monotonically

Vectored scatter-gather slices (&[&[u8]]):
  parts[0]: [hdr0[0..2]]
  parts[1]: [hdr0[2..5] | payload0[0..3]]   <-- header/payload split across slices
  parts[2]: []                              <-- empty slice skipped seamlessly
  parts[3]: [payload0[3..] | hdr1 | payload1]
```

`Cursor<'a>` holds only `data: &'a [u8]` and `offset: usize`. Advancing through `next_record`, `skip_record`, `count_records`, `sum_payload_len`, and `find_kind` touches zero heap memory. Similarly, `count_parts` and `scan_parts` maintain only `(part_idx, byte_idx, global_offset)` on the stack, assembling the 5-byte header in a stack `[u8; 5]` array and skipping payload bytes across slice boundaries.

### 2.3 Failure Modes & Edge Cases

All parsing operations must validate bounds before slicing and never panic on untrusted input:

- **Empty input (`&[]` or empty `parts`):** Exhausted cleanly; `next_record` / `peek_kind` / `find_kind` / `scan_parts` return `Ok(None)`, `skip_record` returns `Ok(false)`, `parse_all` returns `Ok(vec![])`, and counts/sums return `Ok(0)`.
- **Truncated header:** If `0 < remaining < HEADER_LEN` at record start, return `Err(ParseError::TruncatedHeader { offset, remaining })`.
- **Payload exceeds limit:** If decoded `len > MAX_PAYLOAD`, return `Err(ParseError::PayloadTooLarge { offset, len })` immediately—never attempt to allocate or index past the bound.
- **Integer overflow:** Use `checked_add` and `usize::try_from` when computing `offset + HEADER_LEN + payload_len` (and in `write_record` or `parts_total_len`). If arithmetic overflows `usize` (or `payload.len() > u32::MAX as usize` in `write_record`), return `Err(ParseError::LengthOverflow { offset })` (or `None` in `parts_total_len`).
- **Truncated payload:** If fewer than `needed` bytes remain after the 5-byte header (`remaining = avail_after_header < needed`), return `Err(ParseError::TruncatedPayload { offset, needed, remaining })`.
- **Cursor stability on error:** When `next_record`, `peek_kind`, or `skip_record` returns `Err(_)`, `cursor.offset()` must remain unchanged at the start of the offending record.
- **Early exit in `find_kind`:** `find_kind` scans sequentially and returns immediately on the first matching record without parsing trailing bytes (though any malformed record before the match surfaces `Err`).

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 12-02
```

Open `work/12-02/src/lib.rs` and implement the exact public API (zero external dependencies; `std` only, no `libc`):

1. **Constants & Error Type:**
   - `pub const HEADER_LEN: usize = 5;` and `pub const MAX_PAYLOAD: u32 = 1 << 20;`
   - `pub struct Record<'a> { pub kind: u8, pub payload: &'a [u8] }`
   - `pub enum ParseError` (`TruncatedHeader`, `TruncatedPayload`, `PayloadTooLarge`, `LengthOverflow`) + `fmt::Display` and `std::error::Error`.
2. **Mapped Source Abstractions:**
   - `pub trait MappedSource`: `as_slice(&self) -> &[u8]`, plus default `len(&self) -> usize` and `is_empty(&self) -> bool`.
   - `SliceSource<'a>`: `new(data: &'a [u8]) -> Self`, `data(&self) -> &'a [u8]`.
   - `OwnedSource`: `new(data: Vec<u8>) -> Self`, `from_file(path: &Path) -> std::io::Result<Self>`, `data(&self) -> &[u8]`, `into_vec(self) -> Vec<u8>`.
3. **Streaming `Cursor<'a>`:**
   - `new`, `offset`, `remaining`, `is_exhausted`, `next_record`, `peek_kind` (validates frame without advancing `offset`), and `skip_record` (advances `offset` without building `Record`).
4. **Zero-Copy & Vectored Functions:**
   - `parse_all`, `count_records`, `sum_payload_len`, `find_kind`, `write_record`, `parse_mapped`, `cursor_for`.
   - `parts_total_len(parts: &[&[u8]]) -> Option<usize>` (overflow-checked total byte length).
   - `count_parts(parts: &[&[u8]]) -> Result<usize, ParseError>` (zero-allocation frame counting across scatter-gather slices, even when headers or payloads span slice boundaries).
   - `scan_parts(parts: &[&[u8]], kind: u8) -> Result<Option<(usize, usize)>, ParseError>` (returns `(part_index, byte_offset_in_part)` of the first matching record's header start, skipping empty parts).

Run the automated test suite (including the global-allocator zero-allocation verification):

```bash
./learn test 12-02
```

---

## 4. Further Reading

- Linux `mmap(2)` and `readv(2)`/`writev(2)` man pages — page-cache semantics, `MAP_PRIVATE`/`MAP_SHARED`, `SIGBUS`, and scatter-gather `iovec` arrays.
- Andy Pavlo et al., *"Are You Sure You Want to Use MMAP in Your Database Management System?"* (CIDR 2022) — why databases outperform or suffer under `mmap`.
- *The Rustonomicon*, "Lifetimes" & "Subtyping and Variance" — why `&'a [u8]` zero-copy parser views are memory-safe without garbage collection.
- LMDB & FlatBuffers architecture notes — zero-copy memory-mapped data structures in production systems.
