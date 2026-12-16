# Lesson 16-01: Wire-Protocol & Schema Evolution (Backward/Forward Compatibility)

**Track:** `16-system-design-capstones` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 75 min
**Prerequisite:** 04-01

> Reference: Protocol Buffers encoding documentation; gRPC / Protobuf schema-evolution best practices.

---

## 1. Why This Matters

During a rolling deployment, old and new binaries coexist and exchange bytes. A naive positional format (fixed field order, no tags) breaks the moment a field is added, removed, or reordered. Protobuf's TLV framing — `(field_number << 3) | wire_type` tag + payload — lets any reader skip fields it doesn't know and tolerate missing fields, *provided* the schema evolves compatibly: never reuse a tag with a different wire type, never make a previously-absent field suddenly required for old data. This lesson builds that codec plus the automated compatibility linter that gates schema changes in CI.

---

## 2. Core Mental Model

```text
tag = uvarint( (field_number << 3) | wire_type )   field_number > 0
wire types: 0=varint  1=fixed64 (8B LE)  2=length-delimited  5=fixed32 (4B LE)
message = concatenation of fields; unknown fields are preserved verbatim on decode->encode

Kind -> wire: Varint/Bool->0, Fixed64->1, String/Bytes->2, Fixed32->5

Compatibility (old -> new):
 backward (new reader reads old data): breaking iff kind change on a tag,
   or a NEW required field (old data lacks it). Removing fields / adding optional = OK.
 forward  (old reader reads new data): breaking iff kind change on a tag,
   or removing a field that was REQUIRED in old. Adding fields = OK (old skips them).
 full = both. Renaming a field (same number+kind) is always OK.
```

Edge cases: field number 0, wire types 3/4/6/7, truncated varints/fixed values, and length prefixes exceeding remaining bytes are all `ErrCorrupt` on decode. Duplicate field numbers/names in a schema are `ErrInvalidInput`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 16-01
```

Open `work/16-01/wire.go` (package `wireproto`) and implement:

```go
type WireType int // WireVarint=0 WireFixed64=1 WireLen=2 WireFixed32=5
type Kind int     // KindVarint KindBool KindFixed32 KindFixed64 KindString KindBytes
type Field struct { Number int32; Wire WireType; Varint uint64; Fixed32 uint32; Fixed64 uint64; Bytes []byte }
type Message struct { Fields []Field }
type Value struct { Kind Kind; Int int64; Bool bool; F32 uint32; F64 uint64; Str string; Bytes []byte }
func VarintValue(v int64) Value; func BoolValue(v bool) Value; func StringValue(v string) Value
func BytesValue(v []byte) Value; func Fixed32Value(v uint32) Value; func Fixed64Value(v uint64) Value

func Encode(msg *Message) ([]byte, error)
func Decode(data []byte) (*Message, error)
func EncodeMap(fields map[int32]Value) ([]byte, error) // ascending field order
func (m *Message) Find(number int32) (Field, bool)
func (m *Message) GetVarint(number int32) (int64, bool)
func (m *Message) GetBool(number int32) (bool, bool)
func (m *Message) GetString(number int32) (string, bool)
func (m *Message) GetBytes(number int32) ([]byte, bool)

type FieldSchema struct { Number int32; Name string; Kind Kind; Required bool }
type Schema struct { Fields []FieldSchema }
type Mode int // ModeBackward ModeForward ModeFull
type Issue struct { Code string; Field int32; Message string } // codes: wire_type_changed, added_required_field, removed_required_field
type Result struct { Compatible bool; Issues []Issue }
func ValidateSchema(s *Schema) error
func CheckCompatibility(oldS, newS *Schema, mode Mode) (Result, error)
func ValidateMessage(msg *Message, s *Schema) error // required present + wire types match; unknown fields allowed
```

Varints are unsigned LEB128 of the two's-complement `uint64` (negative int64s take 10 bytes, as in Protobuf). Run the suite:

```bash
./learn test 16-01
```

---

## 4. Further Reading

- Protocol Buffers — Encoding & "Updating a Message Type" (compatibility rules).
- Protobuf JSON mapping & unknown-field retention documentation.
- Kleppmann, *Designing Data-Intensive Applications*, ch. 4 (encodings & schema evolution).
