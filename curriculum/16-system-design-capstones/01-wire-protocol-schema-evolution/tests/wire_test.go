package wireproto

import (
	"bytes"
	"math/rand"
	"testing"
)

func roundTrip(t *testing.T, fields map[int32]Value) *Message {
	t.Helper()
	data, err := EncodeMap(fields)
	if err != nil {
		t.Fatal(err)
	}
	msg, err := Decode(data)
	if err != nil {
		t.Fatal(err)
	}
	return msg
}

func TestEncodeDecodeAllKinds(t *testing.T) {
	fields := map[int32]Value{
		1: VarintValue(-150),
		2: StringValue("héllo"),
		3: BoolValue(true),
		4: Fixed32Value(0xDEADBEEF),
		5: Fixed64Value(0x0123456789ABCDEF),
		6: BytesValue([]byte{0, 1, 2, 255}),
		7: StringValue(""),
		8: VarintValue(0),
	}
	msg := roundTrip(t, fields)
	if v, ok := msg.GetVarint(1); !ok || v != -150 {
		t.Fatalf("varint %d %v", v, ok)
	}
	if s, ok := msg.GetString(2); !ok || s != "héllo" {
		t.Fatalf("string %q %v", s, ok)
	}
	if b, ok := msg.GetBool(3); !ok || !b {
		t.Fatalf("bool %v %v", b, ok)
	}
	if f, ok := msg.Find(4); !ok || f.Fixed32 != 0xDEADBEEF {
		t.Fatalf("fixed32 %+v", f)
	}
	if f, ok := msg.Find(5); !ok || f.Fixed64 != 0x0123456789ABCDEF {
		t.Fatalf("fixed64 %+v", f)
	}
	if bs, ok := msg.GetBytes(6); !ok || !bytes.Equal(bs, []byte{0, 1, 2, 255}) {
		t.Fatalf("bytes %v %v", bs, ok)
	}
	if s, ok := msg.GetString(7); !ok || s != "" {
		t.Fatalf("empty string %q %v", s, ok)
	}
	if _, ok := msg.GetVarint(99); ok {
		t.Fatal("missing field should report !ok")
	}
	// re-encode decoded message: byte-identical
	data, _ := EncodeMap(fields)
	re, _ := Encode(msg)
	if !bytes.Equal(data, re) {
		t.Fatalf("re-encode differs %x vs %x", data, re)
	}
	// empty message
	empty, err := EncodeMap(nil)
	if err != nil || len(empty) != 0 {
		t.Fatalf("empty encode %v %v", empty, err)
	}
	m2, err := Decode(nil)
	if err != nil || len(m2.Fields) != 0 {
		t.Fatalf("empty decode %+v %v", m2, err)
	}
}

func TestUnknownFieldPreservation(t *testing.T) {
	// "old" writer sends fields 1,2 ; "new" reader knows only 1.
	data, _ := EncodeMap(map[int32]Value{1: VarintValue(42), 2: StringValue("secret")})
	msg, err := Decode(data)
	if err != nil {
		t.Fatal(err)
	}
	if v, ok := msg.GetVarint(1); !ok || v != 42 {
		t.Fatalf("known field %d %v", v, ok)
	}
	// unknown field 2 preserved through decode->encode cycle
	re, _ := Encode(msg)
	if !bytes.Equal(re, data) {
		t.Fatalf("unknown field lost: %x vs %x", re, data)
	}
	// appending a new known field keeps old bytes parseable by old reader logic
	both, _ := EncodeMap(map[int32]Value{1: VarintValue(42), 2: StringValue("secret"), 3: BoolValue(true)})
	m3, _ := Decode(both)
	if v, _ := m3.GetVarint(1); v != 42 {
		t.Fatalf("forward-read varint %d", v)
	}
}

func TestCorruptInputs(t *testing.T) {
	valid, _ := EncodeMap(map[int32]Value{1: StringValue("hello"), 15: VarintValue(123456)})
	if _, err := Decode(valid[:len(valid)-2]); err == nil {
		t.Fatal("truncated should error")
	}
	if _, err := Decode([]byte{0xFF, 0xFF}); err == nil {
		t.Fatal("truncated varint tag")
	}
	// field number 0: tag byte 0x00
	if _, err := Decode([]byte{0x00, 0x01}); err == nil {
		t.Fatal("field number 0")
	}
	// wire type 3 (start group, unsupported): field 1 wire 3 => tag 0x0B
	if _, err := Decode([]byte{0x0B, 0x01}); err == nil {
		t.Fatal("wire type 3 unsupported")
	}
	// wire type 6
	if _, err := Decode([]byte{0x0E, 0x01}); err == nil {
		t.Fatal("wire type 6 unsupported")
	}
	// length-delimited claiming more than present: field1 wire2 tag=0x0A len=100
	if _, err := Decode([]byte{0x0A, 100, 'a'}); err == nil {
		t.Fatal("overlong bytes")
	}
	// trailing garbage byte after valid message: append incomplete tag
	trail := append(append([]byte(nil), valid...), 0xFF)
	if _, err := Decode(trail); err == nil {
		t.Fatal("trailing torn varint")
	}
	// Encode invalid inputs
	if _, err := Encode(&Message{Fields: []Field{{Number: 0, Wire: WireVarint}}}); err == nil {
		t.Fatal("encode field 0")
	}
	if _, err := Encode(&Message{Fields: []Field{{Number: 1, Wire: WireType(3)}}}); err == nil {
		t.Fatal("encode wire 3")
	}
	if _, err := Encode(nil); err == nil {
		t.Fatal("encode nil")
	}
	if _, err := EncodeMap(map[int32]Value{0: VarintValue(1)}); err == nil {
		t.Fatal("encodemap field 0")
	}
}

func TestRandomRoundTrip(t *testing.T) {
	rng := rand.New(rand.NewSource(42))
	for trial := 0; trial < 100; trial++ {
		fields := map[int32]Value{}
		want := map[int32]int64{}
		for i := 0; i < 8; i++ {
			num := int32(rng.Intn(1000) + 1)
			v := rng.Int63n(1 << 40)
			if rng.Intn(2) == 0 {
				v = -v
			}
			fields[num] = VarintValue(v)
			want[num] = v
		}
		msg := roundTrip(t, fields)
		for num, v := range want {
			got, ok := msg.GetVarint(num)
			if !ok || got != v {
				t.Fatalf("trial %d field %d got %d want %d", trial, num, got, v)
			}
		}
	}
}

func schema(fields ...FieldSchema) *Schema { return &Schema{Fields: fields} }

func TestCompatibilityRules(t *testing.T) {
	oldS := schema(
		FieldSchema{Number: 1, Name: "id", Kind: KindVarint, Required: true},
		FieldSchema{Number: 2, Name: "name", Kind: KindString},
	)
	// identical -> all modes compatible
	for _, mode := range []Mode{ModeBackward, ModeForward, ModeFull} {
		r, err := CheckCompatibility(oldS, oldS, mode)
		if err != nil || !r.Compatible {
			t.Fatalf("identical mode %d: %+v %v", mode, r, err)
		}
	}
	// add optional field: compatible everywhere
	addOpt := schema(oldS.Fields[0], oldS.Fields[1], FieldSchema{Number: 3, Name: "extra", Kind: KindBool})
	for _, mode := range []Mode{ModeBackward, ModeForward, ModeFull} {
		r, _ := CheckCompatibility(oldS, addOpt, mode)
		if !r.Compatible {
			t.Fatalf("add optional mode %d: %+v", mode, r)
		}
	}
	// add REQUIRED field: breaks backward (new reader can't read old data), ok forward
	addReq := schema(oldS.Fields[0], oldS.Fields[1], FieldSchema{Number: 3, Name: "must", Kind: KindBool, Required: true})
	r, _ := CheckCompatibility(oldS, addReq, ModeBackward)
	if r.Compatible || len(r.Issues) == 0 || r.Issues[0].Code != "added_required_field" {
		t.Fatalf("add required backward: %+v", r)
	}
	r, _ = CheckCompatibility(oldS, addReq, ModeForward)
	if !r.Compatible {
		t.Fatalf("add required forward: %+v", r)
	}
	r, _ = CheckCompatibility(oldS, addReq, ModeFull)
	if r.Compatible {
		t.Fatalf("add required full: %+v", r)
	}
	// remove required field (id): breaks forward, ok backward
	removedReq := schema(oldS.Fields[1])
	r, _ = CheckCompatibility(oldS, removedReq, ModeForward)
	if r.Compatible || r.Issues[0].Code != "removed_required_field" {
		t.Fatalf("remove required forward: %+v", r)
	}
	r, _ = CheckCompatibility(oldS, removedReq, ModeBackward)
	if !r.Compatible {
		t.Fatalf("remove required backward: %+v", r)
	}
	// remove optional field: compatible everywhere
	removedOpt := schema(oldS.Fields[0])
	for _, mode := range []Mode{ModeBackward, ModeForward, ModeFull} {
		r, _ := CheckCompatibility(oldS, removedOpt, mode)
		if !r.Compatible {
			t.Fatalf("remove optional mode %d: %+v", mode, r)
		}
	}
	// kind change (tag reuse with different wire type): breaking everywhere
	changed := schema(FieldSchema{Number: 1, Name: "id", Kind: KindString, Required: true}, oldS.Fields[1])
	for _, mode := range []Mode{ModeBackward, ModeForward, ModeFull} {
		r, _ := CheckCompatibility(oldS, changed, mode)
		if r.Compatible || len(r.Issues) == 0 || r.Issues[0].Code != "wire_type_changed" {
			t.Fatalf("kind change mode %d: %+v", mode, r)
		}
	}
	// rename only: compatible
	renamed := schema(FieldSchema{Number: 1, Name: "identifier", Kind: KindVarint, Required: true}, oldS.Fields[1])
	r, _ = CheckCompatibility(oldS, renamed, ModeFull)
	if !r.Compatible {
		t.Fatalf("rename: %+v", r)
	}
	// duplicate numbers/names -> error
	dup := schema(FieldSchema{Number: 1, Name: "a", Kind: KindVarint}, FieldSchema{Number: 1, Name: "b", Kind: KindString})
	if _, err := CheckCompatibility(oldS, dup, ModeFull); err == nil {
		t.Fatal("duplicate number should error")
	}
	if _, err := CheckCompatibility(nil, oldS, ModeFull); err == nil {
		t.Fatal("nil schema should error")
	}
	if err := ValidateSchema(schema(FieldSchema{Number: 0, Name: "x", Kind: KindVarint})); err == nil {
		t.Fatal("field 0 schema")
	}
}

func TestValidateMessage(t *testing.T) {
	s := schema(
		FieldSchema{Number: 1, Name: "id", Kind: KindVarint, Required: true},
		FieldSchema{Number: 2, Name: "name", Kind: KindString},
	)
	msg := roundTrip(t, map[int32]Value{1: VarintValue(7), 99: StringValue("unknown-ok")})
	if err := ValidateMessage(msg, s); err != nil {
		t.Fatalf("valid+unknown: %v", err)
	}
	missing := roundTrip(t, map[int32]Value{2: StringValue("x")})
	if err := ValidateMessage(missing, s); err == nil {
		t.Fatal("missing required")
	}
	badWire := roundTrip(t, map[int32]Value{1: StringValue("not-varint")})
	if err := ValidateMessage(badWire, s); err == nil {
		t.Fatal("wire mismatch")
	}
}

func BenchmarkEncodeDecode(b *testing.B) {
	fields := map[int32]Value{1: VarintValue(42), 2: StringValue("hello"), 3: BoolValue(true)}
	for i := 0; i < b.N; i++ {
		data, err := EncodeMap(fields)
		if err != nil {
			b.Fatal(err)
		}
		if _, err := Decode(data); err != nil {
			b.Fatal(err)
		}
	}
}
