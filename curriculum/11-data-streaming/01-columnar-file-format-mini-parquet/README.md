# Lesson 11-01: Columnar File Format (Mini Parquet: RLE, Dictionary Encoding & Pushdown)

**Track:** `11-data-streaming` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min
**Prerequisite:** 05-01

> Reference: Parquet format paper / Apache Parquet encodings; DuckDB & Velox columnar execution.

---

## 1. Why This Matters

Row stores (Postgres heap, OLTP) interleave every column of a row on the same page, so an analytical query reading one column pays to fetch all of them and cannot compress runs of similar values. Columnar formats (Parquet, ORC) store each column contiguously per row group: a scan projecting 1 of 10 columns reads ~1/10 the bytes, dictionary+RLE encoding shrinks low-cardinality columns dramatically, and per-row-group min/max zone maps let the reader skip whole row groups without decoding them. This is the storage contract underneath every modern lakehouse (Iceberg/Delta over Parquet) and analytical engine.

---

## 2. Core Mental Model

```text
file:  [magic MPQ1][row-group frames...][footer JSON][footerLen u32BE][magic]
frame: [payloadLen u32BE][crc32 u32BE][payload]
payload (per row group) = for each column: [chunkLen u32BE][chunk]
chunk: [null bitmap][dictCount uvarint][dict entries][RLE runs: (count, code)...]
footer: schema, row-group offsets/lengths, per-column min/max/null-count stats
```

Invariants and edge cases:

- **Null bitmap:** 1 bit/row, LSB-first, bit=1 means valid. A row-group chunk with `n` rows has `ceil(n/8)` bitmap bytes. Nulls never match any predicate (including `ne`).
- **Dictionary + RLE:** distinct non-null values in first-seen order; codes run-length encoded. Sentinel code `len(dict)` encodes null runs. Decoding must validate bitmap consistency.
- **Zone maps:** footer stores min/max (over non-nulls) and null count per column per row group. Skip rule per op (e.g. `gt` skips when `max <= pred`; `eq` skips outside `[min,max]`). Skipping must never change results — conservative means decode, never wrongly skip.
- **Row groups:** `rowGroupSize` bounds rows/group; last group may be short. Empty table writes one empty row group.
- **Integrity:** CRC32 per frame; corrupt/truncated files fail at `Open` with `ErrCorrupt`.
- **Types:** `Int64Col`, `StringCol`, `BoolCol`. A non-null `Value` whose other fields are set inconsistently (e.g. `StrValue` in an int column) is `ErrTypeMismatch`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 11-01
```

Open `work/11-01/parquet.go` (package `parquet`) and implement:

```go
type ColType int // Int64Col, StringCol, BoolCol
type ColumnSchema struct { Name string; Type ColType }
type Value struct { Null bool; I int64; S string; B bool }
func IntValue(v int64) Value; func StrValue(v string) Value
func BoolValue(v bool) Value; func NullValue() Value
type Table struct { Schema []ColumnSchema; Columns [][]Value }
func (t Table) NumRows() int
type Op string // OpEq OpLt OpGt OpLte OpGte OpNe
type Predicate struct { Column string; Op Op; Value Value }
type ColumnStats struct { Column string; Min, Max Value; HasMinMax bool; NullCount int }
type RowGroupMeta struct { NumRows int; Stats []ColumnStats }

func WriteFile(path string, t Table, rowGroupSize int) error
func Open(path string) (*File, error)
func (f *File) Schema() []ColumnSchema
func (f *File) NumRows() int
func (f *File) RowGroupCount() int
func (f *File) RowGroups() []RowGroupMeta
func (f *File) Scan(projection []string, pred *Predicate) (Table, error) // nil/empty projection = all columns; nil pred = all rows
```

Errors (sentinels, wrapped with `%w` allowed): `ErrInvalidInput` (bad row-group size, empty/duplicate schema, ragged columns, duplicate projection, null predicate value, bad op), `ErrTypeMismatch`, `ErrColumnNotFound` (projection/predicate), `ErrCorrupt` (bad magic, truncation, CRC mismatch, inconsistent bitmap/dictionary on decode).

Run the automated test suite:

```bash
./learn test 11-01
```

---

## 4. Further Reading

- Apache Parquet format documentation — encodings (PLAIN, RLE, dictionary) and page/row-group statistics.
- "Dremel: Interactive Analysis of Web-Scale Datasets" (VLDB 2010) — columnar nested storage.
- DuckDB storage & compression blog posts — dictionary/RLE/bit-packing in practice.
