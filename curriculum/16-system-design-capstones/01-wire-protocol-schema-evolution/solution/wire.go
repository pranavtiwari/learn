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
	if msg == nil {
		return nil, fmt.Errorf("%w: nil message", ErrInvalidInput)
	}
	var buf bytes.Buffer
	var tmp [binary.MaxVarintLen64]byte
	putU := func(x uint64) { n := binary.PutUvarint(tmp[:], x); buf.Write(tmp[:n]) }
	for _, f := range msg.Fields {
		if f.Number <= 0 {
			return nil, fmt.Errorf("%w: field number must be > 0", ErrInvalidInput)
		}
		switch f.Wire {
		case WireVarint, WireFixed64, WireLen, WireFixed32:
		default:
			return nil, fmt.Errorf("%w: invalid wire type %d", ErrInvalidInput, int(f.Wire))
		}
		putU((uint64(uint32(f.Number)) << 3) | uint64(f.Wire))
		switch f.Wire {
		case WireVarint:
			putU(f.Varint)
		case WireFixed64:
			var b [8]byte
			binary.LittleEndian.PutUint64(b[:], f.Fixed64)
			buf.Write(b[:])
		case WireFixed32:
			var b [4]byte
			binary.LittleEndian.PutUint32(b[:], f.Fixed32)
			buf.Write(b[:])
		case WireLen:
			putU(uint64(len(f.Bytes)))
			buf.Write(f.Bytes)
		}
	}
	return buf.Bytes(), nil
}

func Decode(data []byte) (*Message, error) {
	r := bytes.NewReader(data)
	msg := &Message{Fields: []Field{}}
	for r.Len() > 0 {
		tag, err := binary.ReadUvarint(r)
		if err != nil {
			return nil, fmt.Errorf("%w: bad tag: %v", ErrCorrupt, err)
		}
		num := int32(tag >> 3)
		wt := WireType(tag & 7)
		if num <= 0 {
			return nil, fmt.Errorf("%w: field number %d", ErrCorrupt, num)
		}
		f := Field{Number: num, Wire: wt}
		switch wt {
		case WireVarint:
			v, err := binary.ReadUvarint(r)
			if err != nil {
				return nil, fmt.Errorf("%w: bad varint: %v", ErrCorrupt, err)
			}
			f.Varint = v
		case WireFixed64:
			var b [8]byte
			if _, err := io.ReadFull(r, b[:]); err != nil {
				return nil, fmt.Errorf("%w: truncated fixed64", ErrCorrupt)
			}
			f.Fixed64 = binary.LittleEndian.Uint64(b[:])
		case WireFixed32:
			var b [4]byte
			if _, err := io.ReadFull(r, b[:]); err != nil {
				return nil, fmt.Errorf("%w: truncated fixed32", ErrCorrupt)
			}
			f.Fixed32 = binary.LittleEndian.Uint32(b[:])
		case WireLen:
			l, err := binary.ReadUvarint(r)
			if err != nil || l > 1<<28 || l > uint64(r.Len()) {
				return nil, fmt.Errorf("%w: bad length %d", ErrCorrupt, l)
			}
			f.Bytes = make([]byte, l)
			if _, err := io.ReadFull(r, f.Bytes); err != nil {
				return nil, fmt.Errorf("%w: truncated bytes", ErrCorrupt)
			}
		default:
			return nil, fmt.Errorf("%w: unsupported wire type %d", ErrCorrupt, int(wt))
		}
		msg.Fields = append(msg.Fields, f)
	}
	return msg, nil
}

// EncodeMap encodes field-number -> Value in ascending field-number order.
func EncodeMap(fields map[int32]Value) ([]byte, error) {
	nums := []int32{}
	for n := range fields {
		nums = append(nums, n)
	}
	sort.Slice(nums, func(i, j int) bool { return nums[i] < nums[j] })
	msg := &Message{}
	for _, n := range nums {
		f, err := valueToField(n, fields[n])
		if err != nil {
			return nil, err
		}
		msg.Fields = append(msg.Fields, f)
	}
	return Encode(msg)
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
	if err := ValidateSchema(oldS); err != nil {
		return Result{}, err
	}
	if err := ValidateSchema(newS); err != nil {
		return Result{}, err
	}
	oldIdx := indexSchema(oldS)
	newIdx := indexSchema(newS)
	var issues []Issue
	checkBackward := mode == ModeBackward || mode == ModeFull
	checkForward := mode == ModeForward || mode == ModeFull

	// kind / wire-type change on same number: breaking in both directions
	for num, nf := range newIdx {
		if of, ok := oldIdx[num]; ok {
			if of.Kind != nf.Kind {
				issues = append(issues, Issue{Code: "wire_type_changed", Field: num,
					Message: fmt.Sprintf("field %d (%s) changed kind %d->%d (wire %d->%d)", num, nf.Name, int(of.Kind), int(nf.Kind), int(wireOf(of.Kind)), int(wireOf(nf.Kind)))})
			}
		}
	}
	if checkBackward {
		// new reader must read old data: a NEW required field has no data in old messages
		for num, nf := range newIdx {
			if _, ok := oldIdx[num]; !ok && nf.Required {
				issues = append(issues, Issue{Code: "added_required_field", Field: num,
					Message: fmt.Sprintf("new required field %d (%s) absent in old schema breaks backward compatibility", num, nf.Name)})
			}
		}
	}
	if checkForward {
		// old reader must read new data: removing a field the old schema required breaks it
		for num, of := range oldIdx {
			if _, ok := newIdx[num]; !ok && of.Required {
				issues = append(issues, Issue{Code: "removed_required_field", Field: num,
					Message: fmt.Sprintf("removed field %d (%s) was required in old schema breaks forward compatibility", num, of.Name)})
			}
		}
	}
	sort.Slice(issues, func(i, j int) bool {
		if issues[i].Code != issues[j].Code {
			return issues[i].Code < issues[j].Code
		}
		return issues[i].Field < issues[j].Field
	})
	if issues == nil {
		issues = []Issue{}
	}
	return Result{Compatible: len(issues) == 0, Issues: issues}, nil
}

// ValidateMessage checks required fields are present and present fields use the schema's wire type.
func ValidateMessage(msg *Message, s *Schema) error {
	if err := ValidateSchema(s); err != nil {
		return err
	}
	if msg == nil {
		return fmt.Errorf("%w: nil message", ErrInvalidInput)
	}
	idx := indexSchema(s)
	for _, f := range s.Fields {
		if f.Required {
			if _, ok := msg.Find(f.Number); !ok {
				return fmt.Errorf("%w: required field %d (%s) missing", ErrSchemaMismatch, f.Number, f.Name)
			}
		}
	}
	for _, mf := range msg.Fields {
		if sf, ok := idx[mf.Number]; ok {
			if wireOf(sf.Kind) != mf.Wire {
				return fmt.Errorf("%w: field %d wire type %d, schema wants %d", ErrSchemaMismatch, mf.Number, int(mf.Wire), int(wireOf(sf.Kind)))
			}
		}
		// unknown fields are allowed (preserved)
	}
	return nil
}
