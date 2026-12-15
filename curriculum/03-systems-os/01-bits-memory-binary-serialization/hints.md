# Hints for 03-01: Bits, Memory & Binary Serialization

## Level 1 — Varint Encoding
Encode unsigned LEB128 by peeling 7 bits at a time: take `value & 0x7f`, shift `value >>= 7`; if anything remains, set the `0x80` continuation bit on the emitted byte and repeat. Stop when the remaining value is zero (emit one final byte with the high bit clear).
For signed values, zigzag first: `((v as u64) << 1) ^ ((v >> 63) as u64)`, then encode as unsigned. Decode reverses it: `(n >> 1) as i64 ^ -((n & 1) as i64)`.
Fixed-width little-endian writes are one-liners in std: `self.buf.extend_from_slice(&v.to_le_bytes())`; reads are the mirror image with `from_le_bytes`.

## Level 2 — Strict, Bounds-Checked Decoding
Every read must check bounds *before* touching memory and return `CodecError::UnexpectedEof` instead of panicking — use `slice.get(pos)` or a `remaining() < n` check, and only advance the cursor on success.
For varint decoding, count bytes: at most 10 are legal for a `u64`. The first 9 bytes carry 63 bits, so the 10th byte's payload may only be `0` or `1` — anything larger sets bits beyond bit 63 (`Overflow`), and a continuation bit on the 10th byte means an illegal 11th byte (`InvalidVarint`). Running out of input mid-sequence is `UnexpectedEof`, not `InvalidVarint`.
CRC-16/CCITT-FALSE bitwise: start `crc = 0xFFFF`; for each byte, `crc ^= (byte as u16) << 8`, then 8 times: if the top bit is set, `crc = (crc << 1) ^ 0x1021`, else `crc <<= 1`. Check against `"123456789" → 0x29B1`.

## Level 3 — Record Framing & CRC Validation
Wire format: `len: u32 LE | tag: u8 | payload | crc: u16 LE`, where `payload_len = 1 + payload.len()` and the CRC covers `tag ‖ payload` (frame bytes `4 .. 4 + payload_len`).
Decode in order: (1) fewer than 4 bytes → `UnexpectedEof`; (2) read `payload_len`, reject `< 1` as `InvalidLength`; (3) check `4 + payload_len + 2` fits in the input (use `checked_add`) else `UnexpectedEof` — *before* allocating or slicing; (4) extract tag/payload, compare stored CRC against `crc16_ccitt(&input[4..4+payload_len])`, mismatch → `CrcMismatch`; (5) return `(tag, payload.to_vec(), total)` so callers can parse back-to-back frames from one buffer (trailing bytes are legal).
Zero-copy `Reader::read_bytes` returns a slice of the original buffer — guard it with the same `remaining() < n` → `UnexpectedEof` check and advance `pos` only on success.
