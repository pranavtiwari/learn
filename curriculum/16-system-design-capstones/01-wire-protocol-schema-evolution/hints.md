# Hints for 16-01: Wire-Protocol & Schema Evolution

## Level 1 — TLV Framing

Every field starts with a varint tag `(number<<3)|wire_type`. Wire type 0: one uvarint payload. 1: 8 bytes little-endian. 5: 4 bytes little-endian. 2: uvarint length + that many bytes. Decoding into a generic `[]Field` (instead of a schema-bound struct) is what makes unknown-field preservation free: re-encoding the decoded fields must reproduce the original bytes for everything the reader didn't understand.

## Level 2 — Compatibility Rules

Backward (new reads old): breaking iff a tag changes kind/wire type, or a *new required* field appears. Forward (old reads new): breaking iff a tag changes kind, or a field that was *required in old* is removed. Adding optional fields, removing optional fields, and renames are safe in every mode. Encode these as deterministic issue codes (`wire_type_changed`, `added_required_field`, `removed_required_field`) sorted by code then field.

## Level 3 — Pitfalls

Reject field number 0, wire types 3/4/6/7, truncated varints (including a dangling continuation bit at end of input), and length prefixes larger than the remaining bytes — all as `ErrCorrupt`, never panics or huge allocations (cap lengths). Negative int64 varints encode as their uint64 two's-complement (10 bytes); decoding casts back with `int64(u)`. `ValidateMessage` must allow unknown fields but enforce wire types for known ones and presence for required ones.
