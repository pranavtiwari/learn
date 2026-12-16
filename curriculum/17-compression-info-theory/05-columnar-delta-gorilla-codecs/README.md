# Lesson 17-05: Specialized Columnar & Delta Codecs (Varint, ZigZag, Gorilla Float & Frame-of-Reference)

**Track:** `17-compression-info-theory` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 17-01, 14-01

> Reference: General-purpose codecs (17-02..17-04) ignore column structure. Production stores (Prometheus TSDB, ClickHouse, Parquet) squeeze columns with codecs tuned to their shape.

---

## 1. Why This Matters

A time-series column is not random bytes: timestamps march upward by near-constant steps, sensor floats change slowly, IDs sit in a bounded range. Exploiting that shape beats entropy coding: Facebook's Gorilla paper (VLDB 2015) compressed Prometheus-style float series to ~1.37 bytes/value vs 8 raw; Parquet's `DELTA_BINARY_PACKED` and ClickHouse's DoubleDelta apply delta-of-delta to timestamps; frame-of-reference bit-packing (FOR) is how Parquet dictionary indices and Lucene postings are stored. This lesson builds the integer primitives (LEB128 varint + zigzag, from 03-01's serialization foundations) and the three column codecs on top.

---

## 2. Core Mental Model

### 2.1 Varint and zigzag

Unsigned LEB128 stores 7 bits per byte, little-endian groups, continuation bit `1` on all but the last byte: `300 = 0b100101100` → `0xAC 0x02`. Small numbers cost 1 byte — ideal after delta encoding, where most values are tiny. Signed values first pass through **zigzag**: `0,-1,1,-2,2 → 0,1,2,3,4`, so small-magnitude negatives stay in the cheap varint range. This lesson restricts varints to 64-bit values (max 10 bytes); overflow or truncation raises `ValueError`.

### 2.2 Delta and delta-of-delta

`delta_encode` stores the first value verbatim, then successive differences. `delta_delta_encode` differences again: `[first, d0, d1-d0, d2-d1, ...]`. Perfectly periodic timestamps (step 60s) collapse to `[t0, 60, 0, 0, 0, ...]` — the second-order stream is nearly all zeros, which varints then store in 1 byte each.

### 2.3 Frame-of-reference (FOR) bit-packing

When all values fit a small range, subtract the minimum (`base`), then bit-pack each offset in exactly `bit_width(max_offset)` bits, LSB-first across the byte stream:

| Field | Encoding |
|---|---|
| count | uvarint |
| base (minimum) | signed varint (zigzag + LEB128) |
| bit width | 1 byte |
| payload | `ceil(count * width / 8)` bytes, offsets packed LSB-first |

A constant column has width 0 and no payload. Decoding reads the header, then unpacks `count` fields of `width` bits and adds the base back.

### 2.4 Gorilla XOR floats

Floats that change slowly share most of their IEEE-754 bits with their predecessor. Store the first value raw (8 bytes), then per value the XOR with the previous bit pattern:

- `xor == 0`: one `0` bit (value repeats)
- else write `1`. If the meaningful bits fit inside the *previous* value's leading/trailing-zero window, write `0` and those bits only. Otherwise write `1`, the leading-zero count in 5 bits (clamped to 31), the meaningful-bit count minus 1 in 6 bits, then the meaningful bits; this becomes the new window.

Stream layout: uvarint count, then the MSB-first bitstream. All codecs here are lossless — Gorilla round-trips bit-exactly, including `-0.0` patterns produced by repeated values.

**Edge cases:** empty inputs encode/decode to empty sequences (FOR keeps its 3-byte header). Truncated varints/bitstreams, >64-bit uvarints, and truncated/invalid FOR payloads raise `ValueError`. `encode_uvarint` rejects negatives and values `>= 2**64`; `encode_svarint` rejects values outside signed 64-bit range (so `encode_int_column` requires delta-of-deltas to fit in signed 64-bit). Gorilla decode of an empty blob raises `ValueError`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 17-05
```

Open `work/17-05/columnar_codecs.py` and implement:

1. **Varints** — `encode_uvarint(v) -> bytes`, `decode_uvarint(data, offset=0) -> (v, next_offset)`; `encode_svarint(v)`, `decode_svarint(data, offset=0)` (zigzag).
2. **Deltas** — `delta_encode/decode`, `delta_delta_encode/decode` on `list[int]`.
3. **FOR** — `frame_of_reference_encode(values) -> bytes`, `frame_of_reference_decode(data) -> list[int]` per §2.3.
4. **Gorilla** — `gorilla_encode(values: list[float]) -> bytes`, `gorilla_decode(data) -> list[float]` per §2.4.
5. **Column helper** — `encode_int_column(values) -> bytes` / `decode_int_column(data) -> list[int]`: uvarint count, then signed varints of the delta-of-delta stream.

Run the automated test suite:

```bash
./learn test 17-05
```

---

## 4. Further Reading

- T. Pelkonen et al., "Gorilla: A Fast, Scalable, In-Memory Time Series Database" (VLDB 2015) — the XOR float compression and timestamp delta-of-delta design.
- Prometheus TSDB whitepaper / `tsdb/chunks` XOR chunk encoding — Gorilla in production.
- Apache Parquet `DELTA_BINARY_PACKED` and `RLE` encodings — FOR-style bit-packing with miniblocks in columnar files.
- ClickHouse docs, "Delta and DoubleDelta codecs" — the same second-order trick for timestamps.
