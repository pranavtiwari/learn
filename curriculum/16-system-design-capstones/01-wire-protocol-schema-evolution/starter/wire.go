package wireproto

import (
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"sort"
)

var (
	ErrNotImplemented = errors.New("TODO: not implemented")
	ErrInvalidInput   = errors.New("invalid input")
	ErrCorrupt        = errors.New("corrupt encoding")
	ErrSchemaMismatch = errors.New("message does not match schema")
)

type WireType int

const (
	WireVarint  WireType = 0
	WireFixed64 WireType = 1
	WireLen     WireType = 2
	WireFixed32 WireType = 5
)

type Kind int

const (
	KindVarint Kind = iota
	KindBool
	KindFixed32
	KindFixed64
	KindString
	KindBytes
)

func (k Kind) WireType() (WireType, error) {
	switch k {
	case KindVarint, KindBool:
		return WireVarint, nil
	case KindFixed64:
		return WireFixed64, nil
	case KindString, KindBytes:
		return WireLen, nil
	case KindFixed32:
		return WireFixed32, nil
	}
	return 0, fmt.Errorf("%w: unknown kind %d", ErrInvalidInput, int(k))
}

// Field is one decoded TLV field, preserving unknown fields verbatim.
type Field struct {
	Number  int32
	Wire    WireType
	Varint  uint64
	Fixed32 uint32
	Fixed64 uint64
	Bytes   []byte // for WireLen
}

type Message struct {
	Fields []Field
}

type Value struct {
	Kind  Kind
	Int   int64
	Bool  bool
	F32   uint32
	F64   uint64
	Str   string
	Bytes []byte
}

func VarintValue(v int64) Value   { return Value{Kind: KindVarint, Int: v} }
func BoolValue(v bool) Value      { return Value{Kind: KindBool, Bool: v} }
func StringValue(v string) Value  { return Value{Kind: KindString, Str: v} }
func BytesValue(v []byte) Value   { return Value{Kind: KindBytes, Bytes: append([]byte(nil), v...)} }
func Fixed32Value(v uint32) Value { return Value{Kind: KindFixed32, F32: v} }
func Fixed64Value(v uint64) Value { return Value{Kind: KindFixed64, F64: v} }

func valueToField(num int32, v Value) (Field, error) {
	wt, err := v.Kind.WireType()
	if err != nil {
		return Field{}, err
	}
	f := Field{Number: num, Wire: wt}
	switch v.Kind {
	case KindVarint:
		f.Varint = uint64(v.Int)
	case KindBool:
		if v.Bool {
			f.Varint = 1
		}
	case KindFixed32:
		f.Fixed32 = v.F32
	case KindFixed64:
		f.Fixed64 = v.F64
	case KindString:
		f.Bytes = []byte(v.Str)
	case KindBytes:
		f.Bytes = append([]byte(nil), v.Bytes...)
	}
	return f, nil
}

// EncodeMessageFields encodes generic fields (used for unknown-field preservation).
func Encode(msg *Message) ([]byte, error) {
	_ = msg
	_ = bytes.NewReader
	_ = io.EOF
	_ = binary.MaxVarintLen64
	_ = sort.Strings
	return nil, ErrNotImplemented
}

func Decode(data []byte) (*Message, error) {
	_ = data
	return nil, ErrNotImplemented
}

// EncodeMap encodes field-number -> Value in ascending field-number order.
func EncodeMap(fields map[int32]Value) ([]byte, error) {
	_ = fields
	return nil, ErrNotImplemented
}

func (m *Message) Find(number int32) (Field, bool) {
	if m == nil {
		return Field{}, false
	}
	for _, f := range m.Fields {
		if f.Number == number {
			return f, true
		}
	}
	return Field{}, false
}

func (m *Message) GetVarint(number int32) (int64, bool) {
	f, ok := m.Find(number)
	if !ok || f.Wire != WireVarint {
		return 0, false
	}
	return int64(f.Varint), true
}

func (m *Message) GetBool(number int32) (bool, bool) {
	f, ok := m.Find(number)
	if !ok || f.Wire != WireVarint {
		return false, false
	}
	return f.Varint != 0, true
}

func (m *Message) GetString(number int32) (string, bool) {
	f, ok := m.Find(number)
	if !ok || f.Wire != WireLen {
		return "", false
	}
	return string(f.Bytes), true
}

func (m *Message) GetBytes(number int32) ([]byte, bool) {
	f, ok := m.Find(number)
	if !ok || f.Wire != WireLen {
		return nil, false
	}
	return append([]byte(nil), f.Bytes...), true
}

// --- Schema compatibility ---

type FieldSchema struct {
	Number   int32
	Name     string
	Kind     Kind
	Required bool
}

type Schema struct {
	Fields []FieldSchema
}

type Mode int

const (
	ModeBackward Mode = iota // new reader reads old data
	ModeForward              // old reader reads new data
	ModeFull                 // both
)

type Issue struct {
	Code    string
	Field   int32
	Message string
}

type Result struct {
	Compatible bool
	Issues     []Issue
}

func ValidateSchema(s *Schema) error {
	if s == nil {
		return fmt.Errorf("%w: nil schema", ErrInvalidInput)
	}
	nums := map[int32]string{}
	names := map[string]int32{}
	for _, f := range s.Fields {
		if f.Number <= 0 {
			return fmt.Errorf("%w: field number must be > 0", ErrInvalidInput)
		}
		if _, err := f.Kind.WireType(); err != nil {
			return err
		}
		if prev, ok := nums[f.Number]; ok {
			return fmt.Errorf("%w: duplicate field number %d (%s, %s)", ErrInvalidInput, f.Number, prev, f.Name)
		}
		nums[f.Number] = f.Name
		if f.Name != "" {
			if prev, ok := names[f.Name]; ok {
				return fmt.Errorf("%w: duplicate field name %s (%d, %d)", ErrInvalidInput, f.Name, prev, f.Number)
			}
			names[f.Name] = f.Number
		}
	}
	return nil
}

func indexSchema(s *Schema) map[int32]FieldSchema {
	m := map[int32]FieldSchema{}
	for _, f := range s.Fields {
		m[f.Number] = f
	}
	return m
}

func wireOf(k Kind) WireType {
	w, _ := k.WireType()
	return w
}

// CheckCompatibility: see README for the exact backward/forward rules.
func CheckCompatibility(oldS, newS *Schema, mode Mode) (Result, error) {
	_ = oldS
	_ = newS
	_ = mode
	return Result{}, ErrNotImplemented
}

// ValidateMessage checks required fields are present and present fields use the schema's wire type.
func ValidateMessage(msg *Message, s *Schema) error {
	_ = msg
	_ = s
	return ErrNotImplemented
}
