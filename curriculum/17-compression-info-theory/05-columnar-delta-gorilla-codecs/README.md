# Lesson 17-05: Specialized Columnar & Delta Codecs (Varint, ZigZag, Gorilla Float & Frame-of-Reference)

**Track:** `17-compression-info-theory` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 17-01, 14-01

> Reference: General-purpose codecs (17-02..17-04) ignore column structure. Production stores (Prometheus TSDB, ClickHouse, Parquet) squeeze columns with codecs tuned to their shape.

---

## 1. Why This Matters

A column in an analytical database or time-series store is nothing like random prose: timestamps advance at steady 15s or 60s intervals, sensor metrics and CPU gauges change smoothly or repeat identically, and dictionary/shard IDs sit inside narrow integer ranges. General-purpose byte compressors like LZ4 or bzip2 treat a column of 64-bit integers or IEEE-754 doubles as opaque byte streams, missing the numerical structure right under their nose.

Exploiting column shape delivers dramatic real-world compression at hardware-friendly speeds:

- **Gorilla (Facebook, VLDB 2015)** and **Prometheus TSDB** compress 64-bit time-series floats down to ~1.37 bytes/sample (nearly **6x** smaller than raw 8-byte floats) using bit-level XOR windows.
- **Apache Parquet (`DELTA_BINARY_PACKED`)** and **ClickHouse (`DoubleDelta`)** apply second-order differencing to monotonic timestamps before packing small residuals.
- **Frame-of-Reference (FOR)** bit-packing powers **Apache Lucene** posting lists and Parquet dictionary-encoded pages when values cluster near a shared baseline.

Without careful bit-level engineering, these codecs break silently: naive varints spend 10 bytes on `-1`, 1st-order deltas never reach zero on constant-rate clocks, and unvalidated bit-widths or truncated streams trigger out-of-bounds reads. This lesson builds the complete toolkit—LEB128 varints, ZigZag, delta/delta-of-delta, FOR bit-packing, and Gorilla XOR floats—in bit-exact pure Python.

---

## 2. Core Mental Model

### 2.1 Unsigned LEB128 Varints & ZigZag Signed Mapping

**Unsigned LEB128** encodes a 64-bit integer (`0 <= v < 2**64`) in 7-bit payload groups, least-significant group first, setting the high bit (`0x80`) on every byte except the last:

```text
300 = 0b10_0101100  -->  7-bit groups (LSB first): 0101100 | 0000010
wire bytes:              10101100 00000010  =  0xAC 0x02
                         ^cont=1  ^cont=0
```

Values `0..127` cost 1 byte; `u64::MAX` costs at most 10 bytes (with the 10th byte carrying at most payload `1`). Signed two's-complement negatives like `-1` have all upper bits set, costing 10 bytes under unsigned LEB128. **ZigZag encoding** solves this by interleaving negatives and positives around zero:

```text
signed:    0   -1    1   -2    2   -3    3  ...
unsigned:  0    1    2    3    4    5    6  ...
formula:   encode(v) = (v << 1) ^ (v >> 63)    decode(u) = (u >> 1) ^ -(u & 1)
```

Small-magnitude negatives stay tiny 1-byte varints—essential right after delta encoding.

### 2.2 Delta and Delta-of-Delta Encoding

- **`delta_encode`:** emits `[v0, v1 - v0, v2 - v1, ...]` (and `delta_decode` recovers the original sequence by prefix summation). Monotonically growing counters shrink to small positive steps.
- **`delta_delta_encode`:** applies a second difference pass: `[v0, d0, d1 - d0, d2 - d1, ...]`.

Trace a periodic timestamp series (60s scrapes with minor jitter) through `encode_int_column`:

```text
values:       [1700000000, 1700000060, 1700000120, 1700000181, 1700000240]  (40 bytes raw)
delta:        [1700000000, 60,         60,         61,         59]
delta-delta:  [1700000000, 60,          0,          1,         -2]
svarints:      5 bytes   + 1 byte    + 1 byte    + 1 byte    + 1 byte  =  9 bytes (+1B count)
```

Steady intervals collapse to `0`, and jitter of $\pm 1$ second collapses to `1` and `-2` (`2` and `3` after ZigZag)—each fitting in a single byte!

### 2.3 Frame-of-Reference (FOR) Bit-Packing

When integers cluster inside `[base, base + 2^w - 1]` (e.g., shard IDs `[1000..1015]` or block offsets) rather than marching monotonically, subtracting `base = min(values)` leaves non-negative offsets needing only `width = (max(values) - base).bit_length()` bits each:

| Offset | Field | Encoding |
| :--- | :--- | :--- |
| `0` | `count` | unsigned LEB128 varint |
| `...` | `base` | signed ZigZag varint (`0` when empty) |
| `...` | `width` | 1 byte (`0..64`) |
| `...` | `payload` | `ceil(count * width / 8)` bytes, offsets packed **LSB-first** |

Example: `[100, 103, 101, 102]` has `base = 100`, offsets `[0, 3, 1, 2]` (`00, 11, 01, 10` in 2 bits each). Packed LSB-first into one byte from bit 0 upward: `(0b10 << 6) | (0b01 << 4) | (0b11 << 2) | 0b00 = 0b10011100 = 0x9C`. Constant columns have `width == 0` and zero payload bytes.

### 2.4 Gorilla XOR Floating-Point Compression

IEEE-754 `float64` values pack `1` sign bit, `11` exponent bits, and `52` mantissa bits into 64 bits. Smooth sensor readings keep sign and exponent identical, so `xor = prev_bits ^ cur_bits` carries long runs of leading and trailing zeros. `gorilla_encode` writes `uvarint(count)`, the first 64-bit float verbatim, and then one control path per subsequent value (MSB-first bitstream):

```text
xor = prev_bits ^ cur_bits
 ├── xor == 0  ──► write 0                                (1 bit: exact repeat!)
 └── xor != 0  ──► write 1
       ├── (prev_lead is not None and lead >= prev_lead and trail >= prev_trail):
       │     write 0 + (64 - prev_lead - prev_trail) meaningful bits   (reuse window)
       └── else:
             lead_c = min(lead, 31);  meaningful = 64 - lead_c - trail
             write 1 + lead_c (5b) + (meaningful - 1) (6b) + meaningful bits
             update (prev_lead, prev_trail) = (lead_c, trail)
```

Notice two subtle bit-width invariants: `lead` is clamped to `31` because the header reserves 5 bits (`0..31`), and `meaningful - 1` is written in 6 bits because a non-zero XOR has `1..64` meaningful bits (`0..63` encoded). Because Gorilla operates strictly on raw 64-bit IEEE-754 patterns (`struct` `>Q` / `>d`), decompression is **bit-exact**—even preserving `-0.0` patterns.

### 2.5 Failure Modes & Edge Cases

- **64-bit bounds:** `encode_uvarint` rejects `< 0` or `>= 2**64` with `ValueError`; `encode_svarint` rejects outside `[-2**63, 2**63 - 1]` (so `encode_int_column` requires delta-of-deltas to fit in signed 64-bit). `decode_uvarint` rejects out-of-range `offset`, truncated varints, and `> 10`-byte or `shift == 63 and byte > 1` overflows.
- **Empty inputs:** `delta_*` and `encode_int_column([])` encode/decode to `[]`; `frame_of_reference_encode([])` emits its 3-byte header `(0, 0, 0)` and decodes to `[]`; `gorilla_encode([])` emits `b"\x00"` (`uvarint(0)`), whereas `gorilla_decode(b"")` raises `ValueError`.
- **Corrupt FOR & Gorilla streams:** FOR `width > 64` or truncated headers/payloads raise `ValueError`. In `gorilla_decode`, taking the reuse branch (`1` then `0`) before any prior window exists (`prev_lead is None`), `meaningful > 64 - lead`, or a truncated bitstream all raise `ValueError`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 17-05
```

Open `work/17-05/columnar_codecs.py` and implement in pure Python stdlib:

1. **Varints** — `encode_uvarint(value)`, `decode_uvarint(data, offset=0)`, `encode_svarint(value)`, and `decode_svarint(data, offset=0)`.
2. **Delta codecs** — `delta_encode(values)`, `delta_decode(encoded)`, `delta_delta_encode(values)`, and `delta_delta_decode(encoded)`.
3. **Frame-of-Reference** — `frame_of_reference_encode(values) -> bytes` and `frame_of_reference_decode(data) -> list[int]` per §2.3.
4. **Gorilla XOR** — `gorilla_encode(values) -> bytes` and `gorilla_decode(data) -> list[float]` per §2.4.
5. **Integer column wrapper** — `encode_int_column(values) -> bytes` and `decode_int_column(data) -> list[int]` (uvarint count + signed varints of the delta-of-delta stream).

Run the automated test suite:

```bash
./learn test 17-05
```

---

## 4. Further Reading

- T. Pelkonen et al., "Gorilla: A Fast, Scalable, In-Memory Time Series Database" (VLDB 2015) — the original XOR float window and timestamp delta-of-delta encoding.
- IEEE 754 floating-point internals, distilled in [`papers/floating-point-arithmetic.md`](../../../papers/floating-point-arithmetic.md) — why exponent bits stay stable across smoothly varying floats.
- S. Melnik et al., "Dremel: Interactive Analysis of Web-Scale Datasets" (VLDB 2010), distilled in [`papers/dremel.md`](../../../papers/dremel.md) — columnar layout principles behind Parquet.
- Prometheus TSDB (`tsdb/chunks` XOR encoding), Apache Parquet `DELTA_BINARY_PACKED`, and ClickHouse `Delta`/`DoubleDelta` docs — production deployments of these codecs.
