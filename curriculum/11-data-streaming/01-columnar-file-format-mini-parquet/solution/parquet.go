package parquet

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"hash/crc32"
	"io"
	"os"
)

var (
	ErrNotImplemented = errors.New("TODO: not implemented")
	ErrInvalidInput   = errors.New("invalid input")
	ErrTypeMismatch   = errors.New("type mismatch")
	ErrColumnNotFound = errors.New("column not found")
	ErrCorrupt        = errors.New("corrupt file")
)

type ColType int

const (
	Int64Col ColType = iota
	StringCol
	BoolCol
)

type ColumnSchema struct {
	Name string
	Type ColType
}

type Value struct {
	Null bool
	I    int64
	S    string
	B    bool
}

func IntValue(v int64) Value  { return Value{I: v} }
func StrValue(v string) Value { return Value{S: v} }
func BoolValue(v bool) Value  { return Value{B: v} }
func NullValue() Value        { return Value{Null: true} }

type Table struct {
	Schema  []ColumnSchema
	Columns [][]Value
}

func (t Table) NumRows() int {
	if len(t.Columns) == 0 {
		return 0
	}
	return len(t.Columns[0])
}

type Op string

const (
	OpEq  Op = "eq"
	OpLt  Op = "lt"
	OpGt  Op = "gt"
	OpLte Op = "lte"
	OpGte Op = "gte"
	OpNe  Op = "ne"
)

type Predicate struct {
	Column string
	Op     Op
	Value  Value
}

type ColumnStats struct {
	Column    string
	Min       Value
	Max       Value
	HasMinMax bool
	NullCount int
}

type RowGroupMeta struct {
	NumRows int
	Stats   []ColumnStats
}

type File struct {
	path    string
	schema  []ColumnSchema
	meta    []RowGroupMeta
	groups  []groupMeta
	numRows int
}

type groupMeta struct {
	Offset  int64 `json:"offset"`
	Length  int64 `json:"length"`
	NumRows int   `json:"num_rows"`
}

type footer struct {
	Schema  []ColumnSchema `json:"schema"`
	Groups  []groupMeta    `json:"groups"`
	Meta    []RowGroupMeta `json:"meta"`
	NumRows int            `json:"num_rows"`
	Magic   string         `json:"magic"`
}

var magic = []byte("MPQ1")

func compareValue(a, b Value, typ ColType) int {
	switch typ {
	case Int64Col:
		if a.I < b.I {
			return -1
		} else if a.I > b.I {
			return 1
		}
		return 0
	case StringCol:
		if a.S < b.S {
			return -1
		} else if a.S > b.S {
			return 1
		}
		return 0
	default:
		ai, bi := 0, 0
		if a.B {
			ai = 1
		}
		if b.B {
			bi = 1
		}
		if ai < bi {
			return -1
		} else if ai > bi {
			return 1
		}
		return 0
	}
}

func valueMatches(v Value, pred Predicate, typ ColType) bool {
	if v.Null || pred.Value.Null {
		return false
	}
	c := compareValue(v, pred.Value, typ)
	switch pred.Op {
	case OpEq:
		return c == 0
	case OpNe:
		return c != 0
	case OpLt:
		return c < 0
	case OpGt:
		return c > 0
	case OpLte:
		return c <= 0
	case OpGte:
		return c >= 0
	}
	return false
}

func checkValueType(v Value, typ ColType) error {
	if v.Null {
		if typ != Int64Col && typ != StringCol && typ != BoolCol {
			return fmt.Errorf("%w: unknown type", ErrInvalidInput)
		}
		return nil
	}
	switch typ {
	case Int64Col:
		if v.S != "" || v.B {
			return fmt.Errorf("%w: int column got string/bool value", ErrTypeMismatch)
		}
	case StringCol:
		if v.I != 0 || v.B {
			return fmt.Errorf("%w: string column got non-string value", ErrTypeMismatch)
		}
	case BoolCol:
		if v.I != 0 || v.S != "" {
			return fmt.Errorf("%w: bool column got non-bool value", ErrTypeMismatch)
		}
	default:
		return fmt.Errorf("%w: unknown type", ErrInvalidInput)
	}
	return nil
}

func validateTable(t Table, rowGroupSize int) error {
	if rowGroupSize <= 0 {
		return fmt.Errorf("%w: row group size must be > 0", ErrInvalidInput)
	}
	if len(t.Schema) == 0 {
		return fmt.Errorf("%w: schema empty", ErrInvalidInput)
	}
	if len(t.Columns) != len(t.Schema) {
		return fmt.Errorf("%w: column count mismatch", ErrInvalidInput)
	}
	seen := map[string]bool{}
	for _, c := range t.Schema {
		if c.Name == "" {
			return fmt.Errorf("%w: empty column name", ErrInvalidInput)
		}
		if seen[c.Name] {
			return fmt.Errorf("%w: duplicate column %s", ErrInvalidInput, c.Name)
		}
		seen[c.Name] = true
		if c.Type != Int64Col && c.Type != StringCol && c.Type != BoolCol {
			return fmt.Errorf("%w: bad type", ErrInvalidInput)
		}
	}
	n := len(t.Columns[0])
	for ci, col := range t.Columns {
		if len(col) != n {
			return fmt.Errorf("%w: ragged column %s", ErrInvalidInput, t.Schema[ci].Name)
		}
		for _, v := range col {
			if err := checkValueType(v, t.Schema[ci].Type); err != nil {
				return err
			}
		}
	}
	return nil
}

func encodeColumnChunk(vals []Value, typ ColType) ([]byte, error) {
	var buf bytes.Buffer
	n := len(vals)
	bitmap := make([]byte, (n+7)/8)
	for i, v := range vals {
		if !v.Null {
			bitmap[i/8] |= 1 << uint(i%8)
		}
	}
	buf.Write(bitmap)
	dict := []Value{}
	index := map[string]int{}
	keyOf := func(v Value) string {
		switch typ {
		case Int64Col:
			return fmt.Sprintf("i%d", v.I)
		case StringCol:
			return "s" + v.S
		default:
			return fmt.Sprintf("b%v", v.B)
		}
	}
	codes := make([]int, n)
	for i, v := range vals {
		if v.Null {
			codes[i] = -1
			continue
		}
		k := keyOf(v)
		if idx, ok := index[k]; ok {
			codes[i] = idx
		} else {
			idx = len(dict)
			index[k] = idx
			dict = append(dict, v)
			codes[i] = idx
		}
	}
	var tmp [binary.MaxVarintLen64]byte
	putU := func(x uint64) { m := binary.PutUvarint(tmp[:], x); buf.Write(tmp[:m]) }
	putI := func(x int64) { m := binary.PutVarint(tmp[:], x); buf.Write(tmp[:m]) }
	putU(uint64(len(dict)))
	for _, v := range dict {
		switch typ {
		case Int64Col:
			putI(v.I)
		case StringCol:
			putU(uint64(len(v.S)))
			buf.WriteString(v.S)
		case BoolCol:
			if v.B {
				buf.WriteByte(1)
			} else {
				buf.WriteByte(0)
			}
		}
	}
	sentinel := uint64(len(dict))
	i := 0
	for i < n {
		code := sentinel
		if codes[i] >= 0 {
			code = uint64(codes[i])
		}
		j := i + 1
		for j < n {
			c := sentinel
			if codes[j] >= 0 {
				c = uint64(codes[j])
			}
			if c != code {
				break
			}
			j++
		}
		putU(uint64(j - i))
		putU(code)
		i = j
	}
	return buf.Bytes(), nil
}

func decodeColumnChunk(data []byte, typ ColType, n int) ([]Value, error) {
	r := bytes.NewReader(data)
	bitmap := make([]byte, (n+7)/8)
	if _, err := io.ReadFull(r, bitmap); err != nil {
		return nil, fmt.Errorf("%w: %v", ErrCorrupt, err)
	}
	dc, err := binary.ReadUvarint(r)
	if err != nil {
		return nil, fmt.Errorf("%w: %v", ErrCorrupt, err)
	}
	dict := make([]Value, 0, dc)
	for k := uint64(0); k < dc; k++ {
		switch typ {
		case Int64Col:
			v, err := binary.ReadVarint(r)
			if err != nil {
				return nil, fmt.Errorf("%w: %v", ErrCorrupt, err)
			}
			dict = append(dict, IntValue(v))
		case StringCol:
			l, err := binary.ReadUvarint(r)
			if err != nil || l > 1<<26 {
				return nil, fmt.Errorf("%w: bad string len", ErrCorrupt)
			}
			b := make([]byte, l)
			if _, err := io.ReadFull(r, b); err != nil {
				return nil, fmt.Errorf("%w: %v", ErrCorrupt, err)
			}
			dict = append(dict, StrValue(string(b)))
		case BoolCol:
			b, err := r.ReadByte()
			if err != nil {
				return nil, fmt.Errorf("%w: %v", ErrCorrupt, err)
			}
			dict = append(dict, BoolValue(b != 0))
		}
	}
	out := make([]Value, 0, n)
	for len(out) < n {
		cnt, err := binary.ReadUvarint(r)
		if err != nil {
			return nil, fmt.Errorf("%w: %v", ErrCorrupt, err)
		}
		code, err := binary.ReadUvarint(r)
		if err != nil {
			return nil, fmt.Errorf("%w: %v", ErrCorrupt, err)
		}
		if cnt == 0 || uint64(len(out))+cnt > uint64(n) {
			return nil, fmt.Errorf("%w: bad run", ErrCorrupt)
		}
		for k := uint64(0); k < cnt; k++ {
			if code == uint64(len(dict)) {
				out = append(out, NullValue())
			} else if code < uint64(len(dict)) {
				out = append(out, dict[code])
			} else {
				return nil, fmt.Errorf("%w: dict index oob", ErrCorrupt)
			}
		}
	}
	for i, v := range out {
		valid := bitmap[i/8]>>uint(i%8)&1 == 1
		if valid && v.Null {
			return nil, fmt.Errorf("%w: bitmap mismatch", ErrCorrupt)
		}
		if !valid && !v.Null {
			return nil, fmt.Errorf("%w: bitmap mismatch", ErrCorrupt)
		}
	}
	return out, nil
}

func statsFor(vals []Value, typ ColType, name string) ColumnStats {
	st := ColumnStats{Column: name}
	for _, v := range vals {
		if v.Null {
			st.NullCount++
			continue
		}
		if !st.HasMinMax {
			st.Min = v
			st.Max = v
			st.HasMinMax = true
			continue
		}
		if compareValue(v, st.Min, typ) < 0 {
			st.Min = v
		}
		if compareValue(v, st.Max, typ) > 0 {
			st.Max = v
		}
	}
	return st
}

func WriteFile(path string, t Table, rowGroupSize int) error {
	if err := validateTable(t, rowGroupSize); err != nil {
		return err
	}
	f, err := os.Create(path)
	if err != nil {
		return err
	}
	defer f.Close()
	if _, err := f.Write(magic); err != nil {
		return err
	}
	var groups []groupMeta
	var metas []RowGroupMeta
	n := t.NumRows()
	totalWritten := int64(len(magic))
	for start := 0; start < n || (n == 0 && start == 0); {
		end := start + rowGroupSize
		if end > n {
			end = n
		}
		var rgBuf bytes.Buffer
		meta := RowGroupMeta{NumRows: end - start}
		for ci, cs := range t.Schema {
			chunk, err := encodeColumnChunk(t.Columns[ci][start:end], cs.Type)
			if err != nil {
				return err
			}
			var lb [4]byte
			binary.BigEndian.PutUint32(lb[:], uint32(len(chunk)))
			rgBuf.Write(lb[:])
			rgBuf.Write(chunk)
			meta.Stats = append(meta.Stats, statsFor(t.Columns[ci][start:end], cs.Type, cs.Name))
		}
		payload := rgBuf.Bytes()
		crc := crc32.ChecksumIEEE(payload)
		frameStart := totalWritten
		var hdr [8]byte
		binary.BigEndian.PutUint32(hdr[0:4], uint32(len(payload)))
		binary.BigEndian.PutUint32(hdr[4:8], crc)
		if _, err := f.Write(hdr[:]); err != nil {
			return err
		}
		if _, err := f.Write(payload); err != nil {
			return err
		}
		groups = append(groups, groupMeta{Offset: frameStart, Length: int64(8 + len(payload)), NumRows: end - start})
		metas = append(metas, meta)
		totalWritten += int64(8 + len(payload))
		start = end
		if n == 0 {
			break
		}
	}
	if groups == nil {
		groups = []groupMeta{}
	}
	if metas == nil {
		metas = []RowGroupMeta{}
	}
	foot := footer{Schema: t.Schema, Groups: groups, Meta: metas, NumRows: n, Magic: string(magic)}
	fb, err := json.Marshal(foot)
	if err != nil {
		return err
	}
	if _, err := f.Write(fb); err != nil {
		return err
	}
	var lb [4]byte
	binary.BigEndian.PutUint32(lb[:], uint32(len(fb)))
	if _, err := f.Write(lb[:]); err != nil {
		return err
	}
	if _, err := f.Write(magic); err != nil {
		return err
	}
	return nil
}

func Open(path string) (*File, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	if len(data) < 12 || !bytes.Equal(data[:4], magic) || !bytes.Equal(data[len(data)-4:], magic) {
		return nil, fmt.Errorf("%w: bad magic", ErrCorrupt)
	}
	footLen := binary.BigEndian.Uint32(data[len(data)-8 : len(data)-4])
	if int(footLen) > len(data)-12 {
		return nil, fmt.Errorf("%w: bad footer len", ErrCorrupt)
	}
	footBytes := data[len(data)-8-int(footLen) : len(data)-8]
	var foot footer
	if err := json.Unmarshal(footBytes, &foot); err != nil {
		return nil, fmt.Errorf("%w: %v", ErrCorrupt, err)
	}
	if foot.Magic != string(magic) {
		return nil, fmt.Errorf("%w: bad footer magic", ErrCorrupt)
	}
	for _, g := range foot.Groups {
		if g.Offset < 4 || g.Offset+8 > int64(len(data)) || g.Length < 8 || g.Offset+g.Length > int64(len(data))-8-int64(footLen) {
			return nil, fmt.Errorf("%w: group oob", ErrCorrupt)
		}
		plen := binary.BigEndian.Uint32(data[g.Offset : g.Offset+4])
		if int64(plen)+8 != g.Length {
			return nil, fmt.Errorf("%w: group len mismatch", ErrCorrupt)
		}
		crc := binary.BigEndian.Uint32(data[g.Offset+4 : g.Offset+8])
		if crc32.ChecksumIEEE(data[g.Offset+8:g.Offset+g.Length]) != crc {
			return nil, fmt.Errorf("%w: crc mismatch", ErrCorrupt)
		}
	}
	return &File{path: path, schema: foot.Schema, meta: foot.Meta, groups: foot.Groups, numRows: foot.NumRows}, nil
}

func (f *File) Schema() []ColumnSchema {
	out := make([]ColumnSchema, len(f.schema))
	copy(out, f.schema)
	return out
}
func (f *File) NumRows() int       { return f.numRows }
func (f *File) RowGroupCount() int { return len(f.groups) }
func (f *File) RowGroups() []RowGroupMeta {
	out := make([]RowGroupMeta, len(f.meta))
	copy(out, f.meta)
	return out
}

func (f *File) colIndex(name string) int {
	for i, c := range f.schema {
		if c.Name == name {
			return i
		}
	}
	return -1
}

func (f *File) readGroup(gi int) ([][]Value, error) {
	data, err := os.ReadFile(f.path)
	if err != nil {
		return nil, err
	}
	g := f.groups[gi]
	payload := data[g.Offset+8 : g.Offset+g.Length]
	cols := make([][]Value, len(f.schema))
	pos := 0
	for ci, cs := range f.schema {
		if pos+4 > len(payload) {
			return nil, fmt.Errorf("%w: short chunk", ErrCorrupt)
		}
		l := int(binary.BigEndian.Uint32(payload[pos : pos+4]))
		pos += 4
		if pos+l > len(payload) {
			return nil, fmt.Errorf("%w: short chunk", ErrCorrupt)
		}
		vals, err := decodeColumnChunk(payload[pos:pos+l], cs.Type, g.NumRows)
		if err != nil {
			return nil, err
		}
		cols[ci] = vals
		pos += l
	}
	return cols, nil
}

func skipGroup(meta RowGroupMeta, schema []ColumnSchema, pred *Predicate) bool {
	if pred == nil {
		return false
	}
	ci := -1
	for i, c := range schema {
		if c.Name == pred.Column {
			ci = i
		}
	}
	if ci < 0 || ci >= len(meta.Stats) {
		return false
	}
	st := meta.Stats[ci]
	if !st.HasMinMax {
		return true
	}
	cMin := compareValue(st.Min, pred.Value, schema[ci].Type)
	cMax := compareValue(st.Max, pred.Value, schema[ci].Type)
	switch pred.Op {
	case OpEq:
		return cMin > 0 || cMax < 0
	case OpNe:
		return cMin == 0 && cMax == 0
	case OpLt:
		return cMin >= 0
	case OpGt:
		return cMax <= 0
	case OpLte:
		return cMin > 0
	case OpGte:
		return cMax < 0
	}
	return false
}

func (f *File) Scan(projection []string, pred *Predicate) (Table, error) {
	var projIdx []int
	if len(projection) == 0 {
		for i := range f.schema {
			projIdx = append(projIdx, i)
		}
	} else {
		seen := map[string]bool{}
		for _, name := range projection {
			if seen[name] {
				return Table{}, fmt.Errorf("%w: duplicate projection %s", ErrInvalidInput, name)
			}
			seen[name] = true
			idx := f.colIndex(name)
			if idx < 0 {
				return Table{}, fmt.Errorf("%w: %s", ErrColumnNotFound, name)
			}
			projIdx = append(projIdx, idx)
		}
	}
	predIdx := -1
	if pred != nil {
		predIdx = f.colIndex(pred.Column)
		if predIdx < 0 {
			return Table{}, fmt.Errorf("%w: %s", ErrColumnNotFound, pred.Column)
		}
		switch pred.Op {
		case OpEq, OpNe, OpLt, OpGt, OpLte, OpGte:
		default:
			return Table{}, fmt.Errorf("%w: bad op", ErrInvalidInput)
		}
		if pred.Value.Null {
			return Table{}, fmt.Errorf("%w: predicate null value", ErrInvalidInput)
		}
		if err := checkValueType(pred.Value, f.schema[predIdx].Type); err != nil {
			return Table{}, err
		}
	}
	outSchema := []ColumnSchema{}
	for _, idx := range projIdx {
		outSchema = append(outSchema, f.schema[idx])
	}
	outCols := make([][]Value, len(projIdx))
	for i := range outCols {
		outCols[i] = []Value{}
	}
	for gi := range f.groups {
		if pred != nil && skipGroup(f.meta[gi], f.schema, pred) {
			continue
		}
		cols, err := f.readGroup(gi)
		if err != nil {
			return Table{}, err
		}
		for r := 0; r < f.groups[gi].NumRows; r++ {
			if predIdx >= 0 && !valueMatches(cols[predIdx][r], *pred, f.schema[predIdx].Type) {
				continue
			}
			for oi, idx := range projIdx {
				outCols[oi] = append(outCols[oi], cols[idx][r])
			}
		}
	}
	return Table{Schema: outSchema, Columns: outCols}, nil
}
