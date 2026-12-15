# Lesson 03-01: Bits, Memory, Pointers & Binary Serialization

**Track:** `03-systems-os` | **Difficulty:** L1 (Foundations) | **Language:** Rust | **Est. Time:** 60 min

---

## 1. Why This Matters

Every network packet, database page, log file, and IPC message is just bytes. The moment data leaves one process — or one machine — you must answer questions the language will not answer for you:

- In what **byte order** are multi-byte integers written?
- How does the receiver know where one value ends and the next begins?
- What happens when the input is **truncated, corrupted, or maliciously crafted**?

Binary serialization is where "it works on my machine" goes to die. A struct that looks fine when dumped from memory can silently corrupt when the other side is a different architecture, a different compiler, or a newer version. This lesson builds a small, safe, zero-dependency wire codec in Rust — the same primitives underneath Protobuf varints, DWARF debug info, and length-prefixed RPC framing.

---

## 2. Core Mental Model

### 2.1 Endianness: bytes have an order

A `u32` such as `0x12345678` occupies four bytes. The order they appear in memory or on the wire is the **endianness**:

```text
value 0x12345678

Little-endian (x86, ARM default):   78 56 34 12   (least-significant byte first)
Big-endian (network order):         12 34 56 78   (most-significant byte first)
```

There is no "correct" order — there is only **agreement between writer and reader**. This lesson fixes **little-endian** everywhere (`to_le_bytes` / `from_le_bytes` in Rust std), which matches the host order of most machines your code will run on and lets readers construct values without byte-swapping on common hardware.

> Rule: never send host-endian bytes across a boundary and hope. Name the order in the API (`write_u32_le`) so the contract is visible at the call site.

### 2.2 Alignment & padding: memory layout is not a wire format

In memory, a Rust struct is laid out for the CPU, not for the wire. The compiler may insert **padding bytes** so each field sits at its natural alignment, and with the default `#[repr(Rust)]` it may even **reorder fields**:

```rust
#[repr(Rust)] // default: field order and padding are unspecified!
struct Header {
    tag: u8,      // 1 byte
    // 7 bytes of padding inserted here (uninitialized!)
    count: u64,   // needs 8-byte alignment
}
```

Consequences:

- `size_of::<Header>()` is 16, not 9. The padding bytes contain garbage and leak no meaning.
- Two compilers (or two versions of one compiler) may choose different layouts.
- Casting a byte buffer to a struct pointer (`mem::transmute`) is undefined behavior risk: unaligned accesses, padding, and aliasing rules all bite.

**Safe serialization writes fields one at a time, explicitly, in a documented order** — exactly what this lesson's `Writer` does. If you ever need a C-like stable layout in memory, `#[repr(C)]` fixes field order but padding still exists; `#[repr(packed)]` removes padding but makes unaligned field access awkward. Neither makes the bytes a portable wire format — explicit encoding does.

### 2.3 Varints: small numbers, few bytes

Fixed-width encoding always spends 8 bytes on a `u64`, even for the value `5`. **Unsigned LEB128** (used by DWARF, WebAssembly, and Protobuf) instead spends 7 payload bits per byte, setting the high bit as a "more follows" flag:

```text
300 = 0b10_0101100
split into 7-bit groups (little-endian order):  0101100 | 0000010
bytes:                                          10101100 00000010   =  AC 02
                                                ^cont. bit    ^done
```

Canonical vectors: `0 → [0x00]`, `127 → [0x7F]`, `128 → [0x80, 0x01]`, `300 → [0xAC, 0x02]`, `u64::MAX → 10 bytes`. Small values stay tiny; the worst case is bounded (10 bytes for `u64`).

**Signed values and zigzag.** Naive two's-complement varints encode `-1` as ten bytes — catastrophic for frequently small negative numbers. **Zigzag encoding** first maps signed → unsigned:

```text
0 → 0    -1 → 1    1 → 2    -2 → 3    2 → 4    ...
2^(n-1) alternating around zero, so small magnitudes stay small.
```

i.e. `zigzag(v) = (v << 1) ^ (v >> 63)` (arithmetic shift), then unsigned-LEB128 the result. Decoding inverts it. Note the extremes: `i64::MIN → u64::MAX`, `i64::MAX → u64::MAX - 1`.

**Decoding must be strict.** Two failure classes:

- **Truncated**: the continuation bit promises another byte that never arrives → `UnexpectedEof`.
- **Overflow / invalid**: an 11th byte, or a 10th byte carrying bits above bit 63 (payload `> 1`) → an error, never a silently wrapped value. Without this check, a 10-byte sequence shifts a `u64` by 63+ and panics or wraps in unchecked code — a classic fuzzing crash.

### 2.4 Length-prefix framing: finding message boundaries in a stream

Bytes in a socket or file have no inherent boundaries. This lesson's **record format** prefixes each frame with its length:

| Offset | Field | Size | Meaning |
|---|---|---:|---|
| 0 | `payload_len` | 4 bytes, LE `u32` | `1 (tag) + payload.len()` |
| 4 | `tag` | 1 byte | message/record type |
| 5 | `payload` | `payload_len - 1` bytes | opaque body |
| 5 + payload_len − 1 | `crc` | 2 bytes, LE `u16` | CRC-16/CCITT over `tag ‖ payload` |

Total frame size is `4 + payload_len + 2`. Because the length is known up front, a decoder can (a) check the whole frame is present before reading anything, (b) report exactly how many bytes it consumed so back-to-back frames in one buffer can be split, and (c) reject absurd lengths (`payload_len == 0`, or a length claiming more bytes than exist) instead of allocating gigabytes on an attacker's say-so.

### 2.5 CRC: integrity, not security

The trailing **CRC-16/CCITT-FALSE** (poly `0x1021`, init `0xFFFF`, no reflection, xor-out `0`; check value: CRC of `"123456789"` is `0x29B1`) detects accidental corruption: a flipped bit in the payload changes the computed CRC and the frame is rejected with `CrcMismatch`.

A CRC is **not** a MAC. Anyone can recompute it. It answers "did these bytes survive intact?" — never "did an authorized sender produce them?" For authentication you would need a cryptographic MAC or signature, which is deliberately out of scope here.

### 2.6 Zero-copy readers and bounds checks

`Reader::read_bytes` returns `&'a [u8]` — a slice **into the caller's buffer**, no allocation, no copy. That is the fastest possible read, and it is safe in Rust because the borrow checker ties the slice's lifetime to the input buffer. The price of admission is a bounds check: `remaining() < n` must return `UnexpectedEof` *before* slicing, never panic.

The design principle for the whole codec: **every read is checked, every error is a value, nothing panics on bad input.** Adversarial bytes must produce `Err(...)`, not a crash — decoders sit on trust boundaries.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 03-01
```

Open `work/03-01/src/lib.rs` and implement the public API (signatures are already given; bodies are `todo!()`):

1. **`CodecError`** — `UnexpectedEof`, `InvalidVarint`, `Overflow`, `CrcMismatch`, `InvalidLength`, with `Display` and `std::error::Error`.
2. **Varints** — `encode_uvarint` / `decode_uvarint` (unsigned LEB128; `decode` advances `*offset`, errors on truncation and on >10-byte / >64-bit encodings), `encode_svarint` / `decode_svarint` (zigzag).
3. **`Writer`** — `new`, `write_u8`, `write_u16_le`, `write_u32_le`, `write_u64_le`, `write_uvarint`, `write_svarint`, `write_bytes`, `len`, `is_empty`, `as_slice`, `into_bytes`. Little-endian fixed-width writes via `to_le_bytes`.
4. **`Reader`** — `new`, `position`, `remaining`, `read_u8`, `read_u16_le`, `read_u32_le`, `read_u64_le`, `read_uvarint`, `read_svarint`, and zero-copy `read_bytes(n) -> Result<&'a [u8], CodecError>`. All reads bounds-checked.
5. **`crc16_ccitt`** — CRC-16/CCITT-FALSE (poly `0x1021`, init `0xFFFF`).
6. **Record framing** — `encode_record(tag, payload)` and `decode_record(input) -> (tag, payload, bytes_consumed)` per the wire table in §2.4. Trailing bytes after a frame are allowed (that's what `bytes_consumed` is for); a length field `< 1` is `InvalidLength`; a frame that doesn't fit is `UnexpectedEof`; a bad CRC is `CrcMismatch`.

Constraints: safe Rust only (no `unsafe`), std only (no external crates), no panics on malformed input.

Run the tests:

```bash
./learn test 03-01
```

---

### Fuzz-Safety Checklist

Treat every input byte as hostile. Before you call it done, confirm:

- Truncated varint (continuation bit, then end of buffer) → error, not panic.
- 11-byte varint, and 10th-byte payload `> 1` → error, not wrap-around.
- `decode_record` with `payload_len = 0` or `u32::MAX` on a 3-byte buffer → error, and **no huge allocation** attempted.
- Flipping any single payload/tag byte → `CrcMismatch`.
- `read_bytes` past the end → `UnexpectedEof`, position not advanced past the end.

---

## 4. Further Reading

- *DWARF Debugging Information Format, Version 5*, §7.6 "Variable-Length Data" — the original LEB128 specification.
- Google, *Protocol Buffers — Encoding* (protobuf.dev) — varints and zigzag in production.
- The Rust Reference, "Type Layout" (`repr(Rust)` / `repr(C)` / `repr(packed)`) — why struct layout is not a wire format.
- Greg Cook, *Catalogue of parametrised CRC algorithms* (reveng CRC catalogue) — CRC-16/CCITT-FALSE parameters and check values.
- W. Richard Stevens, *UNIX Network Programming* — length-prefix framing on byte streams.
