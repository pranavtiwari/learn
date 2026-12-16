import hashlib
import random
import struct
import unittest

from packfile import (
    TYPE_BLOB,
    TYPE_COMMIT,
    TYPE_TAG,
    TYPE_TREE,
    apply_delta,
    build_pack_index,
    create_delta,
    lookup_pack_index,
    merge_lines,
    merge_text,
    object_id,
    object_offsets,
    read_pack,
    write_pack,
)


class TestDelta(unittest.TestCase):
    def test_roundtrips(self):
        rng = random.Random(2)
        pairs = [
            (b"", b""),
            (b"", b"insert only"),
            (b"a base blob", b""),
            (b"hello world", b"hello brave new world"),
            (b"line one\nline two\nline three\n", b"line one\nCHANGED\nline three\nline four\n"),
            (bytes(range(256)), bytes(reversed(range(256)))),
            (b"x" * 5000, b"x" * 3000 + b"y" * 2000),
        ]
        for base, target in pairs:
            with self.subTest(base=len(base), target=len(target)):
                self.assertEqual(apply_delta(base, create_delta(base, target)), target)
        base = bytes(rng.randrange(256) for _ in range(800))
        target = base[:100] + b"inserted" + base[108:400] + base[500:]
        self.assertEqual(apply_delta(base, create_delta(base, target)), target)

    def test_similar_target_delta_is_smaller(self):
        base = (b"the quick brown fox\n" * 100)
        target = base.replace(b"quick", b"slow", 1)
        delta = create_delta(base, target)
        self.assertLess(len(delta), len(target) // 4)

    def test_invalid_deltas(self):
        base = b"hello world"
        good = create_delta(base, b"hello!")
        with self.assertRaises(ValueError):
            apply_delta(b"different base!", good)  # header size mismatch
        with self.assertRaises(ValueError):
            apply_delta(base, b"")
        with self.assertRaises(ValueError):
            apply_delta(base, good[:-1])
        with self.assertRaises(ValueError):
            apply_delta(base, good + b"junk")  # trailing bytes
        # Hand-built bad opcodes: header sizes 11 -> 5, then opcode 0.
        with self.assertRaises(ValueError):
            apply_delta(base, b"\x0b\x05\x00")
        # Copy past the end of the base: header 11 -> 4, copy offset 10 size 4.
        with self.assertRaises(ValueError):
            apply_delta(base, b"\x0b\x04\x91\x0a\x04")
        # Overlong varint (> 10 bytes) and truncated varint.
        with self.assertRaises(ValueError):
            apply_delta(base, b"\x80" * 10 + b"\x01\x00")
        with self.assertRaises(ValueError):
            apply_delta(base, b"\x80")
        # Truncated copy offset and truncated copy size.
        with self.assertRaises(ValueError):
            apply_delta(base, b"\x0b\x05\x81")
        with self.assertRaises(ValueError):
            apply_delta(base, b"\x0b\x05\x90")
        # Copy exceeding declared target size.
        with self.assertRaises(ValueError):
            apply_delta(base, b"\x0b\x03\x90\x05")
        # Truncated insert literals and insert exceeding target size.
        with self.assertRaises(ValueError):
            apply_delta(base, b"\x0b\x05\x05ab")
        with self.assertRaises(ValueError):
            apply_delta(base, b"\x0b\x02\x05abcde")

    def test_large_copy_chunking_at_64k(self):
        base = bytes((i * 37) & 0xFF for i in range(70_000))
        target = base + b"tail"
        delta = create_delta(base, target)
        self.assertLess(len(delta), 64)
        self.assertEqual(apply_delta(base, delta), target)
        # Explicit 0x10000 copy opcode (0x80 with zero size bytes -> 65536 bytes from offset 0)
        explicit = b"\x80\x80\x04\x80\x80\x04\x80"
        self.assertEqual(apply_delta(base[:0x10000], explicit), base[:0x10000])


class TestPack(unittest.TestCase):
    OBJECTS = [
        (TYPE_COMMIT, b"tree abc\nparent def\n"),
        (TYPE_TREE, b"100644 blob xyz\tfile.txt\x00"),
        (TYPE_BLOB, b"hello pack world\n" * 20),
        (TYPE_TAG, b"object abc\ntype blob\n"),
        (TYPE_BLOB, b""),
    ]

    def test_object_id_matches_git_formula(self):
        data = b"hello git\n"
        expected = hashlib.sha1(b"blob 10\x00" + data).digest()
        self.assertEqual(object_id(TYPE_BLOB, data), expected)
        self.assertEqual(len(object_id(TYPE_BLOB, data)), 20)
        with self.assertRaises(ValueError):
            object_id(99, data)

    def test_write_read_roundtrip(self):
        pack = write_pack(self.OBJECTS)
        self.assertTrue(pack.startswith(b"PACK"))
        self.assertEqual(read_pack(pack), self.OBJECTS)

    def test_empty_pack(self):
        self.assertEqual(read_pack(write_pack([])), [])
        self.assertEqual(object_offsets(write_pack([])), [])

    def test_offsets_point_at_entries(self):
        pack = write_pack(self.OBJECTS)
        offsets = object_offsets(pack)
        self.assertEqual(len(offsets), len(self.OBJECTS))
        for off, (obj_type, _) in zip(offsets, self.OBJECTS):
            self.assertEqual(pack[off], obj_type)

    def test_corrupt_pack(self):
        pack = bytearray(write_pack(self.OBJECTS))
        with self.assertRaises(ValueError):
            read_pack(b"XXXX" + bytes(pack[4:]))
        tampered = bytearray(pack)
        tampered[20] ^= 0xFF
        with self.assertRaises(ValueError):
            read_pack(bytes(tampered))
        with self.assertRaises(ValueError):
            read_pack(bytes(pack[:15]))
        with self.assertRaises(ValueError):
            write_pack([(99, b"nope")])

    def test_index_lookup(self):
        pack = write_pack(self.OBJECTS)
        index = build_pack_index(pack)
        offsets = object_offsets(pack)
        for (obj_type, data), off in zip(self.OBJECTS, offsets):
            self.assertEqual(lookup_pack_index(index, object_id(obj_type, data)), off)
        self.assertIsNone(lookup_pack_index(index, object_id(TYPE_BLOB, b"absent")))

    def test_index_validation(self):
        pack = write_pack(self.OBJECTS)
        index = build_pack_index(pack)
        with self.assertRaises(ValueError):
            lookup_pack_index(index, b"\x00" * 19)
        bad = bytearray(index)
        bad[-25] ^= 0xFF
        with self.assertRaises(ValueError):
            lookup_pack_index(bytes(bad), object_id(TYPE_BLOB, b"x"))
        with self.assertRaises(ValueError):
            build_pack_index(b"not a pack")

    def test_index_fanout_structure_and_multi_entry_bucket(self):
        # Generate enough deterministic blobs that at least two share the same first oid byte.
        objs = [(TYPE_BLOB, f"item-{i}".encode()) for i in range(40)]
        pack = write_pack(objs)
        index = build_pack_index(pack)
        offsets = object_offsets(pack)
        self.assertEqual(len(index), 256 * 4 + len(objs) * 24 + 40)

        fanout = struct.unpack(">256I", index[: 256 * 4])
        self.assertEqual(fanout[255], len(objs))
        for i in range(255):
            self.assertLessEqual(fanout[i], fanout[i + 1])

        oids_by_bucket: dict[int, list[tuple[bytes, int]]] = {}
        for (t, d), off in zip(objs, offsets):
            oid = object_id(t, d)
            oids_by_bucket.setdefault(oid[0], []).append((oid, off))

        multi = [(b0, items) for b0, items in oids_by_bucket.items() if len(items) >= 2]
        self.assertTrue(multi, "expected at least one multi-entry fanout bucket")
        b0, bucket_items = multi[0]
        prev_count = fanout[b0 - 1] if b0 > 0 else 0
        self.assertEqual(fanout[b0] - prev_count, len(bucket_items))
        for oid, off in bucket_items:
            self.assertEqual(lookup_pack_index(index, oid), off)
        # Missing oid sharing the same bucket prefix returns None.
        absent_same_bucket = bytes([b0]) + b"\xff" * 19
        if all(oid != absent_same_bucket for oid, _ in bucket_items):
            self.assertIsNone(lookup_pack_index(index, absent_same_bucket))

        # Non-monotonic fanout with valid trailer checksum must raise ValueError.
        bad_fanout = bytearray(index)
        struct.pack_into(">II", bad_fanout, 0, 2, 1)
        bad_fanout[-20:] = hashlib.sha1(bytes(bad_fanout[:-20])).digest()
        with self.assertRaises(ValueError):
            lookup_pack_index(bytes(bad_fanout), object_id(*objs[0]))


class TestMergeLines(unittest.TestCase):
    def test_clean_disjoint_edits(self):
        base = ["a", "b", "c", "d", "e"]
        ours = ["A", "b", "c", "d", "e"]
        theirs = ["a", "b", "c", "d", "E"]
        result = merge_lines(base, ours, theirs)
        self.assertTrue(result.clean)
        self.assertEqual(result.conflicts, 0)
        self.assertEqual(result.lines, ["A", "b", "c", "d", "E"])

    def test_identical_edits_merge_once(self):
        result = merge_lines(["a", "b"], ["a", "B"], ["a", "B"])
        self.assertTrue(result.clean)
        self.assertEqual(result.lines, ["a", "B"])

    def test_conflicting_edit_same_line(self):
        result = merge_lines(["a", "b", "c"], ["a", "ours", "c"], ["a", "theirs", "c"])
        self.assertFalse(result.clean)
        self.assertEqual(result.conflicts, 1)
        self.assertEqual(
            result.lines,
            ["a", "<<<<<<< ours", "ours", "=======", "theirs", ">>>>>>> theirs", "c"],
        )

    def test_delete_vs_modify_conflicts(self):
        result = merge_lines(["a", "b", "c"], ["a", "c"], ["a", "B", "c"])
        self.assertEqual(result.conflicts, 1)
        self.assertIn("<<<<<<< ours", result.lines)

    def test_same_point_insertions(self):
        clean = merge_lines(["a", "b"], ["a", "x", "b"], ["a", "x", "b"])
        self.assertTrue(clean.clean)
        self.assertEqual(clean.lines, ["a", "x", "b"])
        clash = merge_lines(["a", "b"], ["a", "x", "b"], ["a", "y", "b"])
        self.assertEqual(clash.conflicts, 1)

    def test_adjacent_edits_are_clean(self):
        # Ours rewrites line 0, theirs rewrites line 1: disjoint spans.
        result = merge_lines(["a", "b", "c"], ["A", "b", "c"], ["a", "B", "c"])
        self.assertTrue(result.clean)
        self.assertEqual(result.lines, ["A", "B", "c"])

    def test_one_side_only_and_noop(self):
        base = ["1", "2", "3"]
        changed = ["1", "2", "3", "4"]
        self.assertEqual(merge_lines(base, changed, base).lines, changed)
        self.assertEqual(merge_lines(base, base, changed).lines, changed)
        self.assertTrue(merge_lines(base, base, base).clean)
        self.assertEqual(merge_lines([], [], []).lines, [])
        self.assertEqual(merge_lines([], ["x"], []).lines, ["x"])

    def test_custom_labels(self):
        result = merge_lines(["a"], ["b"], ["c"], labels=("HEAD", "feature"))
        self.assertEqual(result.lines[0], "<<<<<<< HEAD")
        self.assertEqual(result.lines[-1], ">>>>>>> feature")
        with self.assertRaises(ValueError):
            merge_lines(["a"], ["b"], ["c"], labels=("only",))

    def test_merge_text(self):
        text, conflicts = merge_text("a\nb\nc\n", "A\nb\nc\n", "a\nb\nC\n")
        self.assertEqual((text, conflicts), ("A\nb\nC\n", 0))
        text, conflicts = merge_text("a\n", "b\n", "c\n")
        self.assertEqual(conflicts, 1)
        self.assertIn("<<<<<<< ours", text)
        self.assertEqual(merge_text("", "", ""), ("", 0))

    def test_cascading_multi_edit_conflict_cluster(self):
        base = ["a", "b", "c", "d", "e"]
        # ours makes two separate edits at lines 0 and 2; theirs spans 0..2, linking both into one cluster
        ours = ["A", "b", "C", "d", "e"]
        theirs = ["X", "Y", "Z", "d", "e"]
        result = merge_lines(base, ours, theirs)
        self.assertEqual(result.conflicts, 1)
        self.assertEqual(
            result.lines,
            [
                "<<<<<<< ours",
                "A",
                "b",
                "C",
                "=======",
                "X",
                "Y",
                "Z",
                ">>>>>>> theirs",
                "d",
                "e",
            ],
        )


if __name__ == "__main__":
    unittest.main()
